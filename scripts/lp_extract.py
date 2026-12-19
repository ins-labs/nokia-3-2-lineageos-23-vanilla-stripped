#!/usr/bin/env python3
"""Extract one logical partition out of an Android super (dynamic partitions) image.

vendor lives inside super on this VM, so it cannot be reached by mounting the disk. This
reads the super image's LP metadata directly and copies the partition's linear extents out,
which is enough to edit a file inside it and flash the result back with `fastboot flash
vendor`.

usage: lp_extract.py <super.img> <partition-name> <out.img>
Prints one line of JSON with what it found, so the harness can put it in a milestone.
"""
import json
import struct
import sys

RESERVED = 4096
GEOMETRY_MAGIC = 0x616C4467
HEADER_MAGIC = 0x414C5030
SECTOR = 512


def geometry(f):
    f.seek(0)
    blob = f.read(24)
    if len(blob) < 24:
        raise SystemExit("super image is too small for a geometry block")
    magic, struct_size, checksum, max_size, slots, block_size = struct.unpack("<IIIIII", blob)
    if magic != GEOMETRY_MAGIC:
        raise SystemExit("no LP geometry magic at offset 0 (found 0x%08x)" % magic)
    return {
        "struct_size": struct_size,
        "metadata_max_size": max_size,
        "metadata_slot_count": slots,
        "logical_block_size": block_size,
    }


def header(f):
    f.seek(RESERVED)
    blob = f.read(128)
    magic, major, minor, header_size, header_csum, tables_size, tables_csum = struct.unpack(
        "<IHHIIII", blob[:24]
    )
    if magic != HEADER_MAGIC:
        raise SystemExit("no LP metadata header magic at offset %d (found 0x%08x)" % (RESERVED, magic))
    parts = struct.unpack("<III", blob[24:36])
    extents = struct.unpack("<III", blob[36:48])
    groups = struct.unpack("<III", blob[48:60])
    block_devices = struct.unpack("<III", blob[60:72])
    return {
        "major": major,
        "minor": minor,
        "header_size": header_size,
        "tables_size": tables_size,
        "partitions": parts,
        "extents": extents,
        "groups": groups,
        "block_devices": block_devices,
    }


def table(f, base, descriptor, entry_size_expected):
    offset, num_entries, entry_size = descriptor
    if num_entries == 0:
        return []
    if entry_size != entry_size_expected:
        raise SystemExit("unexpected entry size %d (wanted %d)" % (entry_size, entry_size_expected))
    f.seek(base + offset)
    blob = f.read(num_entries * entry_size)
    return [blob[i * entry_size : (i + 1) * entry_size] for i in range(num_entries)]


def main():
    if len(sys.argv) != 4:
        raise SystemExit(__doc__.strip().splitlines()[-1])
    super_path, want, out_path = sys.argv[1:4]
    with open(super_path, "rb") as f:
        geo = geometry(f)
        hdr = header(f)
        tables_base = RESERVED + hdr["header_size"]
        partitions = table(f, tables_base, hdr["partitions"], 52)
        extents = table(f, tables_base, hdr["extents"], 24)
        found = None
        names = []
        for raw in partitions:
            name = raw[:36].split(b"\x00", 1)[0].decode("utf-8", "replace")
            names.append(name)
            _name, _attrs, first, count, _group = struct.unpack("<36sIIII", raw)
            if name == want:
                found = (first, count)
        if not found:
            raise SystemExit("partition %r not in super; it has %s" % (want, ", ".join(sorted(names))))
        first, count = found
        written = 0
        with open(out_path, "wb") as out:
            for raw in extents[first : first + count]:
                num_sectors, target_type, target_data, _source = struct.unpack("<QIQI", raw)
                if target_type != 0:
                    out.write(b"\x00" * (num_sectors * SECTOR))
                    written += num_sectors * SECTOR
                    continue
                f.seek(target_data * SECTOR)
                remaining = num_sectors * SECTOR
                while remaining:
                    chunk = f.read(min(8 << 20, remaining))
                    if not chunk:
                        raise SystemExit("super image ended early while copying %r" % want)
                    out.write(chunk)
                    remaining -= len(chunk)
                    written += len(chunk)
    print(
        json.dumps(
            {
                "partition": want,
                "bytes": written,
                "extents": count,
                "logical_block_size": geo["logical_block_size"],
                "metadata_major": hdr["major"],
                "metadata_minor": hdr["minor"],
                "all_partitions": sorted(names),
            }
        )
    )


if __name__ == "__main__":
    main()
