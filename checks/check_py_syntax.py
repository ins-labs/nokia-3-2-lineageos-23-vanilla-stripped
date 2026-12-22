#!/usr/bin/env python3
"""CHK-PY-SYNTAX: every tracked *.py compiles.

Rule: R-002 in the plan's RULES.md.

Exit 0 when every tracked Python file compiles. Exit 1 with one `FATAL CHK-PY-SYNTAX ...`
line per file that does not. Exit 2 when the check itself cannot run.

Compiled in memory, not with py_compile, so the check leaves no __pycache__ in the tree it is
judging: a check that writes into the repo can dirty the very tree the gate reads.
"""
import subprocess
import sys
from pathlib import Path

ID = "CHK-PY-SYNTAX"
ROOT = Path(__file__).resolve().parent.parent


def tracked(pattern):
    out = subprocess.run(["git", "-C", str(ROOT), "ls-files", pattern],
                         capture_output=True, text=True)
    if out.returncode != 0:
        print(f"FATAL {ID} git ls-files failed: {out.stderr.strip()}", file=sys.stderr)
        sys.exit(2)
    return [f for f in out.stdout.splitlines() if f.strip()]


def main(argv):
    if "--help" in argv or "-h" in argv:
        print(__doc__)
        return 0
    files = tracked("*.py")
    if not files:
        print(f"FATAL {ID} no tracked *.py files found; the check would pass on nothing",
              file=sys.stderr)
        return 1
    bad = []
    for rel in files:
        try:
            compile((ROOT / rel).read_text(encoding="utf-8"), rel, "exec")
        except SyntaxError as exc:
            bad.append((rel, f"{exc.msg} at line {exc.lineno}"))
        except UnicodeDecodeError as exc:
            bad.append((rel, f"not valid UTF-8: {exc}"))
    for rel, why in bad:
        print(f"FATAL {ID} {rel} does not compile: {why}", file=sys.stderr)
    if bad:
        print(f"{ID}: {len(bad)} of {len(files)} tracked Python files do not compile",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
