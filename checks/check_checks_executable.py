#!/usr/bin/env python3
"""CHK-CHECKS-EXECUTABLE: every check in checks/ is executable and carries a shebang.

Rule: R-003 in the plan's RULES.md.

Exit 0 when every tracked `checks/check_*` is mode 100755 and starts with `#!`. Exit 1 with one
`FATAL CHK-CHECKS-EXECUTABLE ...` line per file that does not. Exit 2 when the check itself
cannot run.

The gate can read a check it cannot run, so a check with the wrong mode would be counted as
coverage while nobody could execute it. This check is the one that keeps that from happening,
and it is deliberately in the registry so the gate covers itself.
"""
import subprocess
import sys
from pathlib import Path

ID = "CHK-CHECKS-EXECUTABLE"
ROOT = Path(__file__).resolve().parent.parent
PREFIX = "checks/check_"


def main(argv):
    if "--help" in argv or "-h" in argv:
        print(__doc__)
        return 0
    out = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-s", "checks"],
                         capture_output=True, text=True)
    if out.returncode != 0:
        print(f"FATAL {ID} git ls-files -s checks failed: {out.stderr.strip()}", file=sys.stderr)
        return 2
    bad = []
    seen = 0
    for line in out.stdout.splitlines():
        parts = line.split(None, 3)
        if len(parts) < 4:
            continue
        mode, rel = parts[0], parts[3]
        if not rel.startswith(PREFIX):
            continue
        seen += 1
        if mode != "100755":
            bad.append((rel, f"is mode {mode}, not 100755"))
            continue
        try:
            with open(ROOT / rel, "rb") as fh:
                head = fh.read(2)
        except OSError as exc:
            bad.append((rel, f"unreadable: {exc}"))
            continue
        if head != b"#!":
            bad.append((rel, "has no shebang"))
    if seen == 0:
        print(f"FATAL {ID} no checks found under {PREFIX}; the check would pass on nothing",
              file=sys.stderr)
        return 1
    for rel, why in bad:
        print(f"FATAL {ID} {rel} {why}", file=sys.stderr)
    if bad:
        print(f"{ID}: {len(bad)} of {seen} checks are not runnable", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
