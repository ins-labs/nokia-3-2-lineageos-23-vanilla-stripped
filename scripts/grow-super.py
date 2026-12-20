#!/usr/bin/env python3
"""Grow the VM disk's `super` partition so it can hold a bigger system image.

The image stays byte-identical; only the disk we build changes. Works on the raw disk:
reads the GPT, grows `super` by just enough, shifts every partition after it forward,
rewrites both GPT copies, and reports the super size and free space before and after.

usage: grow-super.py <raw disk> <image bytes> [margin bytes] [--dry-run]
prints one JSON line
"""
import json
import struct
import sys
import zlib

SS = 512
CHUNK = 4 << 20


def crc(b):
    return zlib.crc32(b) & 0xFFFFFFFF


def rd(f, off, n):
    f.seek(off)
    return f.read(n)


def read_gpt(f):
    h = rd(f, SS, 92)
    if h[:8] != b"EFI PART":
        raise SystemExit("no GPT header at LBA1")
    hsize = struct.unpack_from("<I", h, 12)[0]
    full = rd(f, SS, hsize)
    g = {
        "header_size": hsize,
        "my_lba": struct.unpack_from("<Q", full, 24)[0],
        "alt_lba": struct.unpack_from("<Q", full, 32)[0],
        "first_usable": struct.unpack_from("<Q", full, 40)[0],
        "last_usable": struct.unpack_from("<Q", full, 48)[0],
        "disk_guid": full[56:72],
        "part_lba": struct.unpack_from("<Q", full, 72)[0],
        "num": struct.unpack_from("<I", full, 80)[0],
        "esz": struct.unpack_from("<I", full, 84)[0],
    }
    g["entries"] = bytearray(rd(f, g["part_lba"] * SS, g["num"] * g["esz"]))
    g["array_lbas"] = (g["num"] * g["esz"] + SS - 1) // SS
    return g


def parts_of(g):
    out = []
    for i in range(g["num"]):
        e = g["entries"][i * g["esz"]:(i + 1) * g["esz"]]
        if e[:16] == b"\x00" * 16:
            continue
        first, last = struct.unpack_from("<QQ", e, 32)
        out.append({"i": i, "first": first, "last": last,
                    "name": e[56:128].decode("utf-16-le").rstrip("\x00")})
    return out


def lp_free(f, sup_off, sup_bytes):
    """Highest extent end inside super, read from liblp metadata (geometry at 4096)."""
    geo = rd(f, sup_off + 4096, 4096)
    if struct.unpack_from("<I", geo, 0)[0] != 0x616C4467:
        return None, None
    mmax = struct.unpack_from("<I", geo, 40)[0]
    m = rd(f, sup_off + 12288, 4096)
    if struct.unpack_from("<I", m, 0)[0] != 0x414C5030:
        return None, None
    hsize = struct.unpack_from("<I", m, 8)[0]
    poff, pnum, psz = struct.unpack_from("<III", m, 80)
    eoff, enum, esz2 = struct.unpack_from("<III", m, 92)
    t = m[hsize:]
    ptab = t[poff:poff + pnum * psz]
    etab = t[eoff:eoff + enum * esz2]
    maxend = 0
    names = []
    for i in range(pnum):
        e = ptab[i * psz:(i + 1) * psz]
        name = e[0:36].split(b"\x00")[0].decode("ascii", "replace")
        fei = struct.unpack_from("<I", e, 40)[0]
        ne = struct.unpack_from("<I", e, 44)[0]
        tot = 0
        for k in range(ne):
            ex = etab[(fei + k) * esz2:(fei + k + 1) * esz2]
            ns = struct.unpack_from("<Q", ex, 0)[0]
            td = struct.unpack_from("<Q", ex, 12)[0]
            tot += ns
            maxend = max(maxend, (td + ns) * SS)
        names.append({"name": name, "bytes": tot * SS})
    return {"free": sup_bytes - maxend, "maxend": maxend, "partitions": names,
            "metadata_max_size": mmax}, None


def write_gpt(f, g, disk_last_lba):
    g["alt_lba"] = disk_last_lba
    g["last_usable"] = disk_last_lba - 1 - g["array_lbas"]
    entries = bytes(g["entries"])
    ecrc = crc(entries)
    # primary
    hdr = bytearray(92)
    hdr[0:8] = b"EFI PART"
    struct.pack_into("<I", hdr, 8, 0x00010000)
    struct.pack_into("<I", hdr, 12, 92)
    struct.pack_into("<I", hdr, 20, 0)
    struct.pack_into("<Q", hdr, 24, 1)
    struct.pack_into("<Q", hdr, 32, g["alt_lba"])
    struct.pack_into("<Q", hdr, 40, g["first_usable"])
    struct.pack_into("<Q", hdr, 48, g["last_usable"])
    hdr[56:72] = g["disk_guid"]
    struct.pack_into("<Q", hdr, 72, g["part_lba"])
    struct.pack_into("<I", hdr, 80, g["num"])
    struct.pack_into("<I", hdr, 84, g["esz"])
    struct.pack_into("<I", hdr, 88, ecrc)
    struct.pack_into("<I", hdr, 16, crc(bytes(hdr)))
    f.seek(g["part_lba"] * SS)
    f.write(entries)
    f.seek(SS)
    f.write(bytes(hdr))
    # backup
    bent_lba = disk_last_lba - g["array_lbas"]
    f.seek(bent_lba * SS)
    f.write(entries)
    bh = bytearray(hdr)
    struct.pack_into("<Q", bh, 24, disk_last_lba)
    struct.pack_into("<Q", bh, 32, 1)
    struct.pack_into("<I", bh, 16, 0)
    struct.pack_into("<I", bh, 16, crc(bytes(bh)))
    f.seek(disk_last_lba * SS)
    f.write(bytes(bh))


def main():
    path, need = sys.argv[1], int(sys.argv[2])
    margin = int(sys.argv[3]) if len(sys.argv) > 3 and not sys.argv[3].startswith("-") else (64 << 20)
    dry = "--dry-run" in sys.argv
    size = os.path.getsize(path) if (os := __import__("os")) else 0
    with open(path, "r+b" if not dry else "rb") as f:
        g = read_gpt(f)
        parts = parts_of(g)
        sup = next((p for p in parts if p["name"] == "super"), None)
        if not sup:
            print(json.dumps({"error": "no super partition"}))
            return 1
        sup_off = sup["first"] * SS
        sup_bytes = (sup["last"] - sup["first"] + 1) * SS
        info = lp_free(f, sup_off, sup_bytes)[0]
        if not info:
            print(json.dumps({"error": "no liblp metadata in super"}))
            return 1
        free_before = info["free"]
        want = need + margin
        out = {"super_before": sup_bytes, "free_before": free_before, "need": need, "margin": margin}
        if free_before >= want:
            out.update({"grew": 0, "super_after": sup_bytes, "free_after": free_before})
            print(json.dumps(out))
            return 0
        delta = ((want - free_before) + (1 << 20) - 1) // (1 << 20) * (1 << 20)
        dsec = delta // SS
        out["grow_by"] = delta
        if dry:
            out.update({"dry_run": True, "super_after": sup_bytes + delta,
                        "free_after": free_before + delta})
            print(json.dumps(out))
            return 0
        f.truncate(size + delta)
        # shift everything after super, from the last partition backwards
        after = sorted([p for p in parts if p["first"] > sup["last"]], key=lambda p: -p["first"])
        for p in after:
            n = (p["last"] - p["first"] + 1) * SS
            done = n
            while done > 0:
                take = min(CHUNK, done)
                done -= take
                f.seek(p["first"] * SS + done)
                buf = f.read(take)
                f.seek(p["first"] * SS + done + delta)
                f.write(buf)
            struct.pack_into("<QQ", g["entries"], p["i"] * g["esz"] + 32,
                             p["first"] + dsec, p["last"] + dsec)
        struct.pack_into("<Q", g["entries"], sup["i"] * g["esz"] + 40, sup["last"] + dsec)
        write_gpt(f, g, (size + delta) // SS - 1)
        f.flush()
        g2 = read_gpt(f)
        p2 = next(p for p in parts_of(g2) if p["name"] == "super")
        sup2 = (p2["last"] - p2["first"] + 1) * SS
        info2 = lp_free(f, p2["first"] * SS, sup2)[0]
        out.update({"super_after": sup2, "free_after": info2["free"] if info2 else None,
                    "disk_after": size + delta, "partitions_after": parts_of(g2) and
                    [{"name": p["name"], "first": p["first"]} for p in parts_of(g2)]})
        print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
