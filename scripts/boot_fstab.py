#!/usr/bin/env python3
"""Rewrite the first-stage fstab inside a boot image's ramdisk.

Android's first-stage init mounts /data from the fstab it carries in the ramdisk
(/first_stage_ramdisk/fstab.<hw>), not from the vendor fstab. On this VM vendor and super
are unreachable offline, but boot is a plain GPT partition (vda6), so the same line can be
changed from a partition we can read and write.

usage: boot_fstab.py <boot.img> <out-boot.img> [--strip]
Prints one JSON line: what it found, what it changed, and the ramdisk compression used.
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
CPIO_MAGIC = b"070701"


def read_boot_header(blob):
    if blob[:8] != ANDROID_MAGIC:
        raise SystemExit("not an Android boot image (no ANDROID! magic)")
    header_version = struct.unpack_from("<I", blob, 40)[0] if len(blob) >= 44 else 0
    if header_version >= 3:
        # v3/v4: kernel_size at 8, ramdisk_size at 12, header_size at 20, page always 4096
        kernel_size = struct.unpack_from("<I", blob, 8)[0]
        ramdisk_size = struct.unpack_from("<I", blob, 12)[0]
        kernel_addr = ramdisk_addr = 0
        page_size = PAGE
    else:
        kernel_size, kernel_addr, ramdisk_size, ramdisk_addr = struct.unpack_from("<IIII", blob, 8)
        page_size = struct.unpack_from("<I", blob, 36)[0] or PAGE
    info = {
        "kernel_size": kernel_size,
        "ramdisk_size": ramdisk_size,
        "kernel_addr": kernel_addr,
        "ramdisk_addr": ramdisk_addr,
        "page_size": page_size,
        "header_version": header_version,
    }
    if header_version >= 3:
        info["header_size"] = struct.unpack_from("<I", blob, 20)[0] or 1580
    else:
        info["header_size"] = page_size
    return info


def round_up(n, page):
    return ((n + page - 1) // page) * page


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
        args = ["lz4", "-l", "-c"] if kind == "lz4-legacy" else ["lz4", "-c"]
        out = subprocess.run(args, input=data, capture_output=True)
        if out.returncode != 0:
            raise SystemExit("lz4 compress failed")
        return out.stdout
    return data


def cpio_entries(buf):
    """Yield (header_fields, name, data_offset, data_len, padded_len) for newc archives."""
    off = 0
    while True:
        if buf[off:off + 6] != CPIO_MAGIC:
            if buf[off:off + 6] == b"070702":
                pass
            else:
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


def rewrite(buf, new_data_by_name):
    out = bytearray()
    for fields, name, data_off, filesize in cpio_entries(buf):
        data = new_data_by_name.get(name, buf[data_off:data_off + filesize])
        fields = list(fields)
        fields[6] = len(data)
        header = CPIO_MAGIC + b"".join(b"%08x" % f for f in fields)
        out += header
        out += name.encode() + b"\x00"
        out += b"\x00" * ((-len(out)) % 4)
        out += data
        out += b"\x00" * ((-len(out)) % 4)
    return bytes(out)


def patch_fstab(raw):
    """Strip the /data encryption flags from every first-stage fstab in a cpio archive."""
    changed = {}
    before = after = None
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
        new = re.sub(r",{2,}", ",", new)
        new = re.sub(r",[ \t]*$", "", new, flags=re.M)
        after = [l for l in new.splitlines() if re.search(r"[ \t]/data[ \t]", l)]
        changed[name] = new.encode()
        break
    return changed, before, after


def bare_ramdisk(src, dst, strip):
    blob = open(src, "rb").read()
    raw, kind = decompress(blob)
    names = [name for _f, name, _o, _s in cpio_entries(raw)]
    result = {
        "compression": kind,
        "ramdisk_bytes": len(blob),
        "fstab_entries": [n for n in names if re.search(r"(^|/)fstab", n)][:8],
        "first_stage": [n for n in names if n.startswith("first_stage_ramdisk")][:5],
        "entry_count": len(names),
    }
    changed, before, after = patch_fstab(raw)
    if not changed:
        result["changed"] = False
        result["reason"] = "no fstab entry with a /data record in this ramdisk"
        print(json.dumps(result))
        raise SystemExit(2)
    if not strip:
        result["dry_run"] = True
        result["before"] = before
        print(json.dumps(result))
        return
    open(dst, "wb").write(compress(rewrite(raw, changed), kind))
    result.update({"changed": True, "entry": list(changed)[0], "before": before, "after": after,
                   "out_bytes": os.path.getsize(dst)})
    print(json.dumps(result))


def main():
    if len(sys.argv) < 3:
        raise SystemExit(__doc__.strip().splitlines()[-1])
    src, dst = sys.argv[1], sys.argv[2]
    strip = "--strip" in sys.argv
    blob = open(src, "rb").read()
    if blob[:8] != ANDROID_MAGIC:
        # Not a boot image: a bare ramdisk file, the way a UEFI VM's GRUB loads its initrd.
        bare_ramdisk(src, dst, strip)
        return
    hdr = read_boot_header(blob)
    page = hdr["page_size"]
    rd_off = round_up(hdr["header_size"], page) + round_up(hdr["kernel_size"], page)
    rd = blob[rd_off:rd_off + hdr["ramdisk_size"]]
    raw, kind = decompress(rd)
    names = [(name, filesize) for _f, name, _o, filesize in cpio_entries(raw)]
    fstabs = [n for n, _s in names if re.search(r"(^|/)fstab", n)]
    result = {"compression": kind, "ramdisk_bytes": len(rd), "fstab_entries": fstabs[:8]}
    if not strip:
        result["dry_run"] = True
        print(json.dumps(result))
        return

    changed, before, after = patch_fstab(raw)
    if not changed:
        result["changed"] = False
        result["reason"] = "no fstab entry with a /data record in the ramdisk"
        print(json.dumps(result))
        raise SystemExit(2)

    new_raw = rewrite(raw, changed)
    new_rd = compress(new_raw, kind)
    head = bytearray(blob[:rd_off])
    struct.pack_into("<I", head, 12 if hdr["header_version"] >= 3 else 16, len(new_rd))  # ramdisk_size, unpadded
    out = bytes(head) + new_rd + b"\x00" * ((-len(new_rd)) % page)
    tail_off = rd_off + hdr["ramdisk_size"]
    tail_off = round_up(tail_off, page)
    if len(blob) > tail_off:
        out += blob[tail_off:]
    open(dst, "wb").write(out)
    result.update({
        "changed": True,
        "entry": list(changed)[0],
        "before": before,
        "after": after,
        "new_ramdisk_bytes": len(new_rd),
        "out_bytes": len(out),
    })
    print(json.dumps(result))


if __name__ == "__main__":
    main()
