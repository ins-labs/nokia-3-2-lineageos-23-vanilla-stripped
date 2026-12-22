#!/usr/bin/env python3
"""CHK-SHELL-SYNTAX: every tracked *.sh parses with `bash -n`.

Rule: R-001 and R-002 in the plan's RULES.md.

Exit 0 when every tracked shell script parses. Exit 1 with one `FATAL CHK-SHELL-SYNTAX ...`
line per file that does not. Exit 2 when the check itself cannot run.

A syntax error in a script the pass runs is not a style problem: run-pass.sh exits at the
first bad line, and under `set -e` the pass dies with no verdict. That happened here before
(a heredoc edit broke a script and the lane went red with no reason), so the parse is checked
before anything is pushed rather than discovered by a boot.
"""
import subprocess
import sys
from pathlib import Path

ID = "CHK-SHELL-SYNTAX"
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
    files = tracked("*.sh")
    if not files:
        print(f"FATAL {ID} no tracked *.sh files found; the check would pass on nothing",
              file=sys.stderr)
        return 1
    bad = []
    for rel in files:
        r = subprocess.run(["bash", "-n", rel], cwd=str(ROOT), capture_output=True, text=True)
        if r.returncode != 0:
            first = (r.stderr.strip().splitlines() or ["bash -n failed with no message"])[0]
            bad.append((rel, first))
    for rel, why in bad:
        print(f"FATAL {ID} {rel} does not parse: {why}", file=sys.stderr)
    if bad:
        print(f"{ID}: {len(bad)} of {len(files)} tracked shell scripts do not parse",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
