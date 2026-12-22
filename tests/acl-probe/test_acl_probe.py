#!/usr/bin/env python3
"""The pre-lane ACL probe, run for real: the four writes, and the record it leaves behind.

B12 is "Log agent read-only on logs/, writable replies/ only; cross-write probe must fail
pre-lane". CHK-ACL-PROBE decides the record; this test runs `scripts/acl-probe.sh` itself on this
host, so the mode bits are the ones the lane will meet.

Cases:
  holds    a clean tree           -> logs/ refuses create and append, replies/ allows both, OK
  record   the same run           -> every record line is also in milestones.txt, the lane's log
  rerun    a second run in place  -> still OK, and the tree is not left writable behind it

usage: python3 tests/acl-probe/test_acl_probe.py
exit 0 when every case passes, 1 when one does not.
"""
import os
import pathlib
import re
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
PROBE = ROOT / "scripts" / "acl-probe.sh"


def run(out):
    proc = subprocess.run(["bash", str(PROBE), str(out)], capture_output=True, text=True, timeout=120)
    record = (out / "acl-probe.txt").read_text() if (out / "acl-probe.txt").exists() else ""
    log = (out / "milestones.txt").read_text() if (out / "milestones.txt").exists() else ""
    return proc, record, log


def attempts(record):
    return dict((m.group(1), (m.group(2), m.group(3))) for m in
                re.finditer(r"attempt=(\S+) expect=(\S+) result=(\S+)", record))


def case_holds():
    out = pathlib.Path(tempfile.mkdtemp())
    proc, record, _log = run(out)
    assert proc.returncode == 0, f"probe rc={proc.returncode}: {record or proc.stderr[-400:]}"
    got = attempts(record)
    assert got == {"logs-create": ("deny", "denied"), "logs-append": ("deny", "denied"),
                   "replies-create": ("allow", "allowed"), "replies-append": ("allow", "allowed")}, got
    assert "verdict=OK" in record, record


def case_record():
    out = pathlib.Path(tempfile.mkdtemp())
    _proc, record, log = run(out)
    lines = [l for l in record.splitlines() if l.strip()]
    assert lines, "no record"
    for line in lines:
        assert line in log, f"record line not in the lane's log: {line}"


def case_rerun():
    out = pathlib.Path(tempfile.mkdtemp())
    first, record, _log = run(out)
    assert first.returncode == 0, record
    second, record2, _log = run(out)
    assert second.returncode == 0, f"a second run failed: {record2}"
    assert "verdict=OK" in record2, record2
    mode = oct((out / "acl-probe-tree" / "logs").stat().st_mode)[-3:]
    assert mode[-3] in "2367", f"the probe left logs/ writable: {mode}"


def main():
    failures = 0
    for name, fn in (("holds", case_holds), ("record", case_record), ("rerun", case_rerun)):
        try:
            fn()
            print(f"  {name}: ok")
        except AssertionError as exc:
            failures += 1
            print(f"  {name}: FAIL {exc}")
    print(f"{3 - failures}/3 cases pass")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
