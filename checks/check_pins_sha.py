#!/usr/bin/env python3
"""CHK-PINS-SHA: every pinned hash in scripts/pins.env is a full SHA-256.

Rule: R-006 in the plan's RULES.md.

Exit 0 when every `*_SHA256=` value in scripts/pins.env is 64 lowercase hex characters, and the
file pins at least one. Exit 1 with one `FATAL CHK-PINS-SHA ...` line per bad value. Exit 2 when
the check itself cannot run.

The pass compares a downloaded image against these values with `sha256sum -c`. A truncated or
uppercase value does not fail the download: it fails the comparison, after the transfer, with
`sha256sum: WARNING: 1 computed checksum did NOT match` and a pass that dies somewhere later.
So the value is checked before it is used, and the message names the key rather than the value.
"""
import re
import sys
from pathlib import Path

ID = "CHK-PINS-SHA"
ROOT = Path(__file__).resolve().parent.parent
PINS = "scripts/pins.env"
LINE = re.compile(r"^\s*([A-Z0-9_]*_SHA256)\s*=\s*(.*?)\s*$")
SHA = re.compile(r"^[0-9a-f]{64}$")


def main(argv):
    if "--help" in argv or "-h" in argv:
        print(__doc__)
        return 0
    path = ROOT / PINS
    if not path.is_file():
        print(f"FATAL {ID} {PINS} does not exist; nothing is pinned", file=sys.stderr)
        return 1
    bad = []
    seen = 0
    for n, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        if line.lstrip().startswith("#"):
            continue
        m = LINE.match(line)
        if not m:
            continue
        key, value = m.group(1), m.group(2)
        value = value.strip('"').strip("'")
        seen += 1
        if not SHA.match(value):
            shape = f"{len(value)} characters" if value else "empty"
            case = ""
            if value and value == value.upper() and value != value.lower():
                case = ", uppercase"
            bad.append((n, key, f"{shape}{case}"))
    if seen == 0:
        print(f"FATAL {ID} {PINS} pins no hash at all; the check would pass on nothing",
              file=sys.stderr)
        return 1
    for n, key, why in bad:
        print(f"FATAL {ID} {PINS}:{n} {key} is not a full SHA-256 ({why}); "
              f"want 64 lowercase hex characters", file=sys.stderr)
    if bad:
        print(f"{ID}: {len(bad)} of {seen} pinned hashes are not full SHA-256 values",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
