#!/usr/bin/env python3
"""Print the byte offset and size of the `vendor` logical partition inside a raw VM disk.

The disk's `super` partition holds liblp metadata: geometry at super+4096, metadata slot 0 at
super+12288, and each logical partition's extents give a sector offset relative to super.

usage: lp-vendor.py <raw disk>   ->   "<offset bytes> <size bytes>" on stdout
"""
import struct
import sys

SS = 512


def main():
    path = sys.argv[1]
    with open(path, "rb") as f:
        def rd(off, n):
            f.seek(off)
            return f.read(n)

        hdr = rd(SS, SS)
        if hdr[:8] != b"EFI PART":
            return 1
        part_lba = struct.unpack_from("<Q", hdr, 72)[0]
        num = struct.unpack_from("<I", hdr, 80)[0]
        esz = struct.unpack_from("<I", hdr, 84)[0]
        ents = rd(part_lba * SS, num * esz)
        sup = None
        for i in range(num):
            e = ents[i * esz:(i + 1) * esz]
            if e[:16] == b"\x00" * 16:
                continue
            if e[56:128].decode("utf-16-le").rstrip("\x00") == "super":
                first = struct.unpack_from("<Q", e, 32)[0]
                sup = first * SS
        if sup is None:
            return 2
        geo = rd(sup + 4096, 4096)
        if struct.unpack_from("<I", geo, 0)[0] != 0x616C4467:
            return 3
        mmax = struct.unpack_from("<I", geo, 40)[0] or 65536
        for slot in range(2):
            m = rd(sup + 12288 + slot * mmax, 4096)
            if struct.unpack_from("<I", m, 0)[0] != 0x414C5030:
                continue
            hsize = struct.unpack_from("<I", m, 8)[0]
            poff, pnum, psz = struct.unpack_from("<III", m, 80)
            eoff, enum, esz2 = struct.unpack_from("<III", m, 92)
            t = m[hsize:]
            ptab = t[poff:poff + pnum * psz]
            etab = t[eoff:eoff + enum * esz2]
            for i in range(pnum):
                e = ptab[i * psz:(i + 1) * psz]
                if e[0:36].split(b"\x00")[0] != b"vendor":
                    continue
                fei = struct.unpack_from("<I", e, 40)[0]
                ne = struct.unpack_from("<I", e, 44)[0]
                ex = etab[fei * esz2:(fei + 1) * esz2]
                ns = struct.unpack_from("<Q", ex, 0)[0]
                td = struct.unpack_from("<Q", ex, 12)[0]
                print("%d %d" % (sup + td * SS, ns * SS))
                return 0
    return 4


if __name__ == "__main__":
    sys.exit(main())
