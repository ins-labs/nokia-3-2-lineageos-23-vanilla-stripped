#!/usr/bin/env python3
"""Rewrite the first-stage fstab inside a ramdisk, wherever the disk keeps it.

Android's first-stage init mounts /data from the fstab the ramdisk carries at
/first_stage_ramdisk/fstab.<hw>, not from the vendor fstab. Vendor lives inside super and
is unreachable offline; the ramdisk is not, so the same /data line can be changed where it
actually takes effect.

Three shapes are handled:
  ANDROID!  boot image v0-v4 (kernel + ramdisk, or v3/v4 with no kernel)
  VNDRBOOT  vendor_boot image, including the v4 vendor ramdisk table (fragments)
  anything else is treated as a bare ramdisk file, which is what a GRUB initrd is.

usage: boot_fstab.py <in> <out> [--strip] [--dump]
  default   dry run: report what the image holds, change nothing
  --strip   rewrite the /data record and write <out>
  --dump    print the structure of every level (header, fragments, cpio entries)

Prints one JSON line. Exits 2 when there is no fstab entry with a /data record.
"""
import gzip
import io
import json
import os
import re
import struct
import subprocess
import sys

PAGE = 4096
ANDROID_MAGIC = b"ANDROID!"
VNDR_MAGIC = b"VNDRBOOT"
CPIO_MAGIC = b"070701"


def u32(blob, off):
    return struct.unpack_from("<I", blob, off)[0]


def round_up(n, page):
    return ((n + page - 1) // page) * page


# ---------------------------------------------------------------- decompression

def decompress(data):
    if data[:2] == b"\x1f\x8b":
        return gzip.decompress(data), "gzip"
    if data[:4] == b"\x04\x22\x4d\x18":
        out = subprocess.run(["lz4", "-d", "-c"], input=data, capture_output=True)
        if out.returncode != 0:
            raise SystemExit("lz4 decompress failed: " + out.stderr.decode()[:200])
        return out.stdout, "lz4"
    if data[:4] == b"\x02\x21\x4c\x18":
        out = subprocess.run(["lz4", "-d", "-c", "-l"], input=data, capture_output=True)
        if out.returncode != 0:
            raise SystemExit("lz4 (legacy) decompress failed")
        return out.stdout, "lz4-legacy"
    return data, "none"


def compress(data, kind):
    if kind == "gzip":
        buf = io.BytesIO()
        with gzip.GzipFile(fileobj=buf, mode="wb", compresslevel=6, mtime=0) as gz:
            gz.write(data)
        return buf.getvalue()
    if kind in ("lz4", "lz4-legacy"):
        args = ["lz4", "-l", "-9", "-c"] if kind == "lz4-legacy" else ["lz4", "-9", "-c"]
        out = subprocess.run(args, input=data, capture_output=True)
        if out.returncode != 0:
            raise SystemExit("lz4 compress failed")
        return out.stdout
    return data


# ---------------------------------------------------------------- cpio

def cpio_entries(buf):
    """Yield (fields, name, data_offset, filesize) for a newc archive."""
    off = 0
    while True:
        if buf[off:off + 6] not in (b"070701", b"070702"):
            raise SystemExit("cpio: unexpected magic at offset %d" % off)
        fields = [int(buf[off + 6 + i * 8: off + 14 + i * 8], 16) for i in range(13)]
        namesize, filesize = fields[11], fields[6]
        name_start = off + 110
        name = buf[name_start:name_start + namesize - 1].decode("utf-8", "replace")
        data_off = name_start + namesize
        data_off += (-data_off) % 4
        yield fields, name, data_off, filesize
        off = data_off + filesize
        off += (-off) % 4
        if name == "TRAILER!!!":
            break


def rewrite_cpio(buf, new_data_by_name):
    out = bytearray()
    for fields, name, data_off, filesize in cpio_entries(buf):
        data = new_data_by_name.get(name, buf[data_off:data_off + filesize])
        fields = list(fields)
        fields[6] = len(data)
        out += CPIO_MAGIC + b"".join(b"%08x" % f for f in fields)
        out += name.encode() + b"\x00"
        out += b"\x00" * ((-len(out)) % 4)
        out += data
        out += b"\x00" * ((-len(out)) % 4)
    return bytes(out)


def patch_fstab(raw):
    """Strip the /data encryption flags from the first fstab in a cpio archive."""
    for _f, name, data_off, filesize in cpio_entries(raw):
        if not re.search(r"(^|/)fstab", name):
            continue
        text = raw[data_off:data_off + filesize].decode("utf-8", "replace")
        if not re.search(r"[ \t]/data[ \t]", text):
            continue
        before = [l for l in text.splitlines() if re.search(r"[ \t]/data[ \t]", l)]
        new = re.sub(r"metadata_encryption=[^,\s]*", "", text)
        new = re.sub(r"keydirectory=[^,\s]*", "", new)
        new = re.sub(r"forceencrypt=[^,\s]*", "", new)
        new = re.sub(r"fileencryption=[^,\s]*", "", new)
        new = re.sub(r"checkpoint=[^,\s]*", "", new)
        new = re.sub(r",{2,}", ",", new)
        new = re.sub(r",[ \t]*$", "", new, flags=re.M)
        after = [l for l in new.splitlines() if re.search(r"[ \t]/data[ \t]", l)]
        return name, new.encode(), before, after
    return None


def fstab_texts(data, limit=1200):
    """Every fstab entry in a ramdisk, with the /data record first, for diagnosis."""
    try:
        raw, kind = decompress(data)
        out = []
        for _f, name, data_off, filesize in cpio_entries(raw):
            if not re.search(r"(^|/)fstab", name):
                continue
            text = raw[data_off:data_off + filesize].decode("utf-8", "replace")
            keep = [l for l in text.splitlines() if re.search(r"[ \t]/data[ \t]", l)] or text.splitlines()[:2]
            out.append({"name": name, "data": keep[:3]})
        return out
    except SystemExit as exc:
        return [{"error": str(exc)}]


def describe_ramdisk(data):
    """Report what a ramdisk blob holds without changing it."""
    info = {"bytes": len(data)}
    try:
        raw, kind = decompress(data)
    except SystemExit as exc:
        info["error"] = str(exc)
        return info
    info["compression"] = kind
    try:
        names = [n for _f, n, _o, _s in cpio_entries(raw)]
    except SystemExit as exc:
        info["error"] = str(exc)
        info["head"] = data[:8].hex()
        return info
    info["entry_count"] = len(names)
    info["fstab_entries"] = [n for n in names if re.search(r"(^|/)fstab", n)][:8]
    info["first_stage"] = [n for n in names if n.startswith("first_stage_ramdisk")][:8]
    return info


# ---------------------------------------------------------------- vendor_boot

def vendor_boot_fragments(blob):
    """Return (header fields, [(name, type, bytes)])."""
    header_version = u32(blob, 8)
    page = u32(blob, 12) or PAGE
    vr_size = u32(blob, 24)
    header_size = u32(blob, 2096)
    dtb_size = u32(blob, 2100)
    vr_off = round_up(header_size, page)
    dtb_off = vr_off + round_up(vr_size, page)
    table_off = dtb_off + round_up(dtb_size, page)
    info = {
        "kind": "vendor_boot",
        "header_version": header_version,
        "page_size": page,
        "header_size": header_size,
        "vendor_ramdisk_size": vr_size,
        "dtb_size": dtb_size,
        "table_off": table_off,
    }
    if header_version < 4:
        return info, [("vendor_ramdisk", None, blob[vr_off:vr_off + vr_size])], None
    table_size = u32(blob, 2112)
    entry_num = u32(blob, 2116)
    entry_size = u32(blob, 2120) or 108
    info.update({"table_size": table_size, "table_entry_num": entry_num, "table_entry_size": entry_size})
    table = bytearray(blob[table_off:table_off + table_size])
    frags = []
    for i in range(entry_num):
        base = i * entry_size
        size, offset, rtype = struct.unpack_from("<III", table, base)
        name = table[base + 12:base + 44].split(b"\x00")[0].decode("utf-8", "replace")
        frags.append((name, rtype, blob[vr_off + offset: vr_off + offset + size], offset, size, base))
    return info, frags, table


# ---------------------------------------------------------------- main paths

def handle_boot_image(blob, dst, strip, dump):
    header_version = u32(blob, 40) if len(blob) >= 44 else 0
    if header_version >= 3:
        kernel_size, ramdisk_size, page = u32(blob, 8), u32(blob, 12), PAGE
        header_size = u32(blob, 20) or 1580
    else:
        kernel_size, ramdisk_size = u32(blob, 8), u32(blob, 16)
        page = u32(blob, 36) or PAGE
        header_size = page
    rd_off = round_up(header_size, page) + round_up(kernel_size, page)
    rd = blob[rd_off:rd_off + ramdisk_size]
    result = {"kind": "boot_image", "header_version": header_version, "page_size": page,
              "ramdisk_size": ramdisk_size}
    result.update(describe_ramdisk(rd) if dump else {})
    if not ramdisk_size:
        result["changed"] = False
        result["reason"] = "the boot image carries no ramdisk"
        return result, None
    raw, kind = decompress(rd)
    hit = patch_fstab(raw)
    if not hit:
        result["changed"] = False
        result["reason"] = "no fstab entry with a /data record in the boot ramdisk"
        result["entries"] = describe_ramdisk(rd).get("fstab_entries")
        return result, None
    entry, new_bytes, before, after = hit
    if not strip:
        result.update({"changed": True, "dry_run": True, "entry": entry, "before": before, "after": after})
        return result, None
    new_rd = compress(rewrite_cpio(raw, {entry: new_bytes}), kind)
    head = bytearray(blob[:rd_off])
    struct.pack_into("<I", head, 12 if header_version >= 3 else 16, len(new_rd))
    out = bytes(head) + new_rd + b"\x00" * ((-len(new_rd)) % page)
    tail_off = round_up(rd_off + ramdisk_size, page)
    out += blob[tail_off:]
    if len(out) > len(blob):
        out = out[:len(blob)]
    elif len(out) < len(blob):
        out += b"\x00" * (len(blob) - len(out))
    open(dst, "wb").write(out)
    result.update({"changed": True, "entry": entry, "before": before, "after": after,
                   "new_ramdisk_size": len(new_rd), "out_bytes": len(out)})
    return result, out


def handle_vendor_boot(blob, dst, strip, dump):
    info, frags, table = vendor_boot_fragments(blob)
    page = info["page_size"]
    result = dict(info)
    result["fragments"] = [{"name": name, "type": rtype, "size": len(data)} for name, rtype, data, *_ in frags]
    if dump:
        result["ramdisks"] = {name: describe_ramdisk(data) for name, _t, data, *_ in frags}
    patched = None
    new_frags = []
    for item in frags:
        name, rtype, data = item[0], item[1], item[2]
        try:
            raw, kind = decompress(data)
            hit = patch_fstab(raw)
        except SystemExit:
            hit = None
        if hit and patched is None:
            entry, new_bytes, before, after = hit
            result.update({"changed": True, "fragment": name, "entry": entry,
                           "before": before, "after": after})
            patched = compress(rewrite_cpio(raw, {entry: new_bytes}), kind) if strip else data
            new_frags.append((name, rtype, patched))
        else:
            new_frags.append((name, rtype, data))
    if patched is None:
        result["changed"] = False
        result["reason"] = "no fstab entry with a /data record in any vendor ramdisk fragment"
        return result, None
    if not strip:
        result["dry_run"] = True
        return result, None

    # Rebuild: header | vendor_ramdisk (fragments in table order) | dtb | table | bootconfig
    vr = b"".join(f[2] for f in new_frags)
    header_size = info["header_size"]
    head = bytearray(blob[:header_size])
    struct.pack_into("<I", head, 24, len(vr))
    new_table = None
    if table is not None:
        new_table = bytearray(table)
        offset = 0
        for i, (_name, _rtype, data) in enumerate(new_frags):
            base = i * info["table_entry_size"]
            struct.pack_into("<II", new_table, base, len(data), offset)
            offset += len(data)
    out = bytearray(head)
    out += b"\x00" * (round_up(header_size, page) - len(head))
    out += vr + b"\x00" * ((-len(vr)) % page)
    dtb_off = round_up(header_size, page) + round_up(info["vendor_ramdisk_size"], page)
    dtb = blob[dtb_off:dtb_off + info["dtb_size"]]
    out += dtb + b"\x00" * ((-len(dtb)) % page)
    tail_start = info["table_off"] + (info["table_size"] if table is not None else 0)
    if new_table is not None:
        out += bytes(new_table) + b"\x00" * ((-len(new_table)) % page)
    out += blob[round_up(tail_start, page):]
    # The input is a whole partition dump. Write back exactly the same number of bytes: a
    # recompressed ramdisk can be a little larger than the original, and a write past the
    # partition's end is what "No space left on device" was. The tail is zero padding, so
    # trimming it loses nothing.
    if len(out) > len(blob):
        result["trimmed_bytes"] = len(out) - len(blob)
        out = out[:len(blob)]
    elif len(out) < len(blob):
        out += b"\x00" * (len(blob) - len(out))
    open(dst, "wb").write(bytes(out))
    result.update({"out_bytes": len(out), "new_vendor_ramdisk_size": len(vr)})
    return result, bytes(out)


def handle_bare(blob, dst, strip, dump):
    result = {"kind": "bare_ramdisk"}
    result.update(describe_ramdisk(blob))
    raw, kind = decompress(blob)
    hit = patch_fstab(raw)
    if not hit:
        result["changed"] = False
        result["reason"] = "no fstab entry with a /data record in this ramdisk"
        return result, None
    entry, new_bytes, before, after = hit
    if not strip:
        result.update({"changed": True, "dry_run": True, "entry": entry, "before": before, "after": after})
        return result, None
    out = compress(rewrite_cpio(raw, {entry: new_bytes}), kind)
    open(dst, "wb").write(out)
    result.update({"changed": True, "entry": entry, "before": before, "after": after,
                   "out_bytes": len(out)})
    return result, out


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    strip = "--strip" in sys.argv
    dump = "--dump" in sys.argv
    show_fstabs = "--fstabs" in sys.argv
    if len(args) < 2:
        raise SystemExit("usage: boot_fstab.py <in> <out> [--strip] [--dump]")
    src, dst = args[0], args[1]
    blob = open(src, "rb").read()
    if show_fstabs:
        result = {"kind": "fstabs", "path": src}
        try:
            if blob[:8] == VNDR_MAGIC:
                info, frags, _t = vendor_boot_fragments(blob)
                result["fragments"] = [{"name": f[0], "size": len(f[2]), "fstabs": fstab_texts(f[2])} for f in frags]
            elif blob[:8] == ANDROID_MAGIC:
                header_version = u32(blob, 40) if len(blob) >= 44 else 0
                if header_version >= 3:
                    kernel_size, ramdisk_size, page, header_size = u32(blob, 8), u32(blob, 12), PAGE, u32(blob, 20) or 1580
                else:
                    kernel_size, ramdisk_size = u32(blob, 8), u32(blob, 16)
                    page = u32(blob, 36) or PAGE
                    header_size = page
                rd_off = round_up(header_size, page) + round_up(kernel_size, page)
                result["fstabs"] = fstab_texts(blob[rd_off:rd_off + ramdisk_size])
            else:
                result["fstabs"] = fstab_texts(blob)
        except SystemExit as exc:
            result["error"] = str(exc)
        print(json.dumps(result))
        return
    try:
        if blob[:8] == ANDROID_MAGIC:
            result, _out = handle_boot_image(blob, dst, strip, dump)
        elif blob[:8] == VNDR_MAGIC:
            result, _out = handle_vendor_boot(blob, dst, strip, dump)
        else:
            result, _out = handle_bare(blob, dst, strip, dump)
    except SystemExit as exc:
        result = {"kind": "unknown", "changed": False, "error": str(exc), "head": blob[:16].hex()}
        print(json.dumps(result))
        raise SystemExit(2)
    print(json.dumps(result))
    if result.get("changed") is False:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
