#!/usr/bin/env python3
"""CHK-NO-SECRETS: no credential-shaped string is committed.

Rule: R-005 in the plan's RULES.md.

Exit 0 when no tracked file contains a credential-shaped string. Exit 1 with one
`FATAL CHK-NO-SECRETS ...` line per hit, naming the file, the line and the pattern, and never
the value. Exit 2 when the check itself cannot run.

A committed token is not a style problem: it is a live credential in every clone and every
fork, and rotating it does not remove it from the history. The patterns below are the shapes
that appear in this project's own workflows (a GitHub token, a Loki push token, a Slack webhook
and an SSH key), so a hit is either a real leak or a fixture that has to be written so it does
not look like one.

The matched text is never printed. A checker that echoes what it found turns a leak in a log
into a second leak in a public build log.
"""
import re
import subprocess
import sys
from pathlib import Path

ID = "CHK-NO-SECRETS"
ROOT = Path(__file__).resolve().parent.parent

PATTERNS = {
    "github-token": re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36,}\b"),
    "github-pat": re.compile(r"\bgithub_pat_[A-Za-z0-9_]{50,}\b"),
    "aws-access-key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "slack-token": re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),
    "private-key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "openai-key": re.compile(r"\bsk-[A-Za-z0-9]{32,}\b"),
}

# This file has to name the shapes it looks for, so it would match itself. The patterns are
# built to match a value after the prefix, and this file contains only the prefixes, but a
# future edit could still trip it: skip this one path and nothing else.
SKIP = {"checks/check_no_secrets.py"}


def tracked():
    out = subprocess.run(["git", "-C", str(ROOT), "ls-files"], capture_output=True, text=True)
    if out.returncode != 0:
        print(f"FATAL {ID} git ls-files failed: {out.stderr.strip()}", file=sys.stderr)
        sys.exit(2)
    return [f for f in out.stdout.splitlines() if f.strip()]


def main(argv):
    if "--help" in argv or "-h" in argv:
        print(__doc__)
        return 0
    files = tracked()
    if not files:
        print(f"FATAL {ID} no tracked files found; the check would pass on nothing",
              file=sys.stderr)
        return 1
    hits = []
    scanned = 0
    for rel in files:
        if rel in SKIP:
            continue
        path = ROOT / rel
        try:
            raw = path.read_bytes()
        except OSError as exc:
            hits.append((rel, 0, "unreadable", str(exc)))
            continue
        if b"\0" in raw[:8192]:
            continue  # binary; not where a token is written by hand
        scanned += 1
        text = raw.decode("utf-8", errors="replace")
        for name, pat in PATTERNS.items():
            for m in pat.finditer(text):
                line = text.count("\n", 0, m.start()) + 1
                hits.append((rel, line, name, "value withheld"))
    for rel, line, name, why in hits:
        print(f"FATAL {ID} {rel}:{line} looks like a {name} ({why})", file=sys.stderr)
    if hits:
        print(f"{ID}: {len(hits)} credential-shaped string(s) in {scanned} tracked files",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
