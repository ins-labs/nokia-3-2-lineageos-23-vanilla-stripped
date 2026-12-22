#!/usr/bin/env python3
"""CHK-VENDOR-RC-EXISTS: every guest script an rc starts is a file in the tree.

Rule: R-004 in the plan's RULES.md.

Exit 0 when every `service <name> /system/bin/sh /vendor/etc/<script>` line in a tracked
`zz-harness-serial*.rc` names a file that exists in the same directory as that rc. Exit 1 with
one `FATAL CHK-VENDOR-RC-EXISTS ...` line per missing script. Exit 2 when the check itself
cannot run.

The rc is injected into the vendor image and the scripts next to it are injected beside it, so
"the service is defined" and "the file is there" are two different facts and only the first one
is visible in the rc. The harness has already lost a capture this way: the rc started a service
whose script had not been copied, init logged a missing binary, the console stayed silent, and
nothing in the run said why. This is the check for that failure, in the direction that catches
it.
"""
import re
import subprocess
import sys
from pathlib import Path

ID = "CHK-VENDOR-RC-EXISTS"
ROOT = Path(__file__).resolve().parent.parent
SERVICE = re.compile(r"^service\s+(\S+)\s+.*?(/vendor/etc/[^\s;]+)\s*$")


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
    rcs = tracked("*zz-harness-serial*.rc")
    if not rcs:
        print(f"FATAL {ID} no zz-harness-serial rc files found; the check would pass on nothing",
              file=sys.stderr)
        return 1
    bad = []
    checked = 0
    for rel in rcs:
        rc = ROOT / rel
        vendor_dir = rc.parent
        try:
            lines = rc.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError as exc:
            bad.append((rel, 0, f"unreadable: {exc}"))
            continue
        for n, line in enumerate(lines, 1):
            m = SERVICE.match(line.strip())
            if not m:
                continue
            checked += 1
            svc, path = m.group(1), m.group(2)
            name = path.rsplit("/", 1)[-1]
            target = vendor_dir / name
            if not target.is_file():
                bad.append((rel, n, f"service {svc} runs {path} but {vendor_dir.relative_to(ROOT)}/{name} does not exist"))
    if checked == 0:
        print(f"FATAL {ID} no /vendor/etc services found in {len(rcs)} rc file(s); "
              f"the check would pass on nothing", file=sys.stderr)
        return 1
    for rel, n, why in bad:
        print(f"FATAL {ID} {rel}:{n} {why}", file=sys.stderr)
    if bad:
        print(f"{ID}: {len(bad)} of {checked} vendor services have no script", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
