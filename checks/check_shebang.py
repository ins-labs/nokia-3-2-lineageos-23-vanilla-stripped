#!/usr/bin/env python3
"""CHK-SHEBANG: every tracked file marked executable starts with `#!`.

Rule: R-002 in the plan's RULES.md.

Exit 0 when every executable file in the index (mode 100755) begins with `#!`. Exit 1 with one
`FATAL CHK-SHEBANG ...` line per file that does not. Exit 2 when the check itself cannot run.

The mode and the first two bytes have to agree. A file that is executable but has no
interpreter line fails at exec time with "Exec format error", which reads like a broken
binary rather than a missing shebang, and the failure lands on whoever runs it, not on the
change that made it executable.
"""
import subprocess
import sys
from pathlib import Path

ID = "CHK-SHEBANG"
ROOT = Path(__file__).resolve().parent.parent


def main(argv):
    if "--help" in argv or "-h" in argv:
        print(__doc__)
        return 0
    out = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-s"],
                         capture_output=True, text=True)
    if out.returncode != 0:
        print(f"FATAL {ID} git ls-files -s failed: {out.stderr.strip()}", file=sys.stderr)
        return 2
    bad = []
    seen = 0
    for line in out.stdout.splitlines():
        parts = line.split(None, 3)
        if len(parts) < 4:
            continue
        mode, rel = parts[0], parts[3]
        if mode != "100755":
            continue
        seen += 1
        try:
            with open(ROOT / rel, "rb") as fh:
                head = fh.read(2)
        except OSError as exc:
            bad.append((rel, f"unreadable: {exc}"))
            continue
        if head != b"#!":
            bad.append((rel, f"starts with {head!r}, not b'#!'"))
    if seen == 0:
        print(f"FATAL {ID} no executable files in the index; the check would pass on nothing",
              file=sys.stderr)
        return 1
    for rel, why in bad:
        print(f"FATAL {ID} {rel} is mode 100755 but {why}", file=sys.stderr)
    if bad:
        print(f"{ID}: {len(bad)} of {seen} executable files have no shebang", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
