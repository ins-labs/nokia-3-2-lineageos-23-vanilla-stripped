#!/usr/bin/env python3
"""CHK-ACL-PROBE: the log agent could not write to logs/, could write to replies/, before the lane.

Plan row B12: "Log agent read-only on logs/, writable replies/ only; cross-write probe must fail
pre-lane | check: `acl-probe`"

The lane runs `scripts/acl-probe.sh` before it flashes or boots anything. That probe builds the
log agent's tree under the lane directory - `logs/` read-only, `replies/` writable - and tries the
four writes the contract is about: create and append inside logs/ (both must be refused) and
create and append inside replies/ (both must be allowed). It records every attempt twice:

  acl-probe.txt   the probe's own record, one line per attempt:
                    acl-probe tree=<dir> logs=<mode> files=<mode> replies=<mode> uid=<n>
                    acl-probe attempt=logs-create expect=deny result=denied rc=1 path=...
                    ...
                    acl-probe verdict=OK|FAIL|VOID
  milestones.txt  the same lines, stamped, because that is the file the lane uploads and the
                  evidence has to be in the lane's own log, not only in the probe's memory

What is decided, and from what:

  ACL-PROBE-MISSING      there is no acl-probe.txt: the lane ran no probe, so nothing is shown
                         about who may write where (exit 2)
  ACL-PROBE-VOID         the probe ran as root, which ignores the mode bits: a write that succeeds
                         proves nothing, so the probe refuses to certify
  ACL-NOT-IN-LANE-LOG    a line of the record is not in milestones.txt: the evidence did not reach
                         the lane's log
  ACL-INCOMPLETE         one of the four attempts is missing
  ACL-MODE-WRITABLE      the tree line says logs/ or its files were left writable, so the attempt
                         results below it cannot be the contract's
  ACL-CROSS-WRITE-ALLOWED a write inside logs/ was allowed
  ACL-REPLY-WRITE-DENIED a write inside replies/ was refused
  ACL-PROBE-FAILED       the probe's own verdict is FAIL or is absent

usage: check_acl_probe.py <lane-dir>
exit 0 when the probe's record holds, 1 when it does not, 2 when there is nothing to decide.
"""
import re
import sys
from pathlib import Path

ATTEMPTS = {"logs-create": "denied", "logs-append": "denied",
            "replies-create": "allowed", "replies-append": "allowed"}


class Refusal(Exception):
    def __init__(self, code, detail, rc=1):
        super().__init__(f"FATAL CHK-ACL-PROBE {code}: {detail}")
        self.rc = rc


def writable(mode):
    """True when the owner write bit is set on a three-digit mode."""
    return bool(mode) and mode[-3] in "2367"


def main(argv):
    if not argv:
        print("usage: check_acl_probe.py <lane-dir>", file=sys.stderr)
        return 2
    lane = Path(argv[0])
    record = lane / "acl-probe.txt"
    milestones = lane / "milestones.txt"
    if not record.exists():
        print(f"FATAL CHK-ACL-PROBE ACL-PROBE-MISSING: {record} is absent: the lane ran no pre-lane probe")
        return 2
    lines = [l.strip() for l in record.read_text(errors="replace").splitlines() if l.strip()]
    if not lines:
        print(f"FATAL CHK-ACL-PROBE ACL-PROBE-MISSING: {record} is empty")
        return 2
    try:
        if any("verdict=VOID" in l for l in lines):
            raise Refusal("ACL-PROBE-VOID",
                          "the probe ran as root, which ignores the mode bits, so its writes prove nothing")
        tree = next((l for l in lines if " tree=" in l), None)
        if tree is None:
            raise Refusal("ACL-INCOMPLETE", "the record has no tree line naming the modes it tested")
        modes = dict(re.findall(r"\b(logs|files|replies)=(\d+)", tree))
        for name in ("logs", "files"):
            if writable(modes.get(name, "")):
                raise Refusal("ACL-MODE-WRITABLE",
                              f"{name}={modes.get(name)} in the tree line: the probe left a writable "
                              f"{name} behind and then reported on it")
        seen = {}
        for line in lines:
            m = re.search(r"attempt=(\S+) expect=(\S+) result=(\S+)", line)
            if m:
                seen[m.group(1)] = (m.group(2), m.group(3))
        missing = [name for name in ATTEMPTS if name not in seen]
        if missing:
            raise Refusal("ACL-INCOMPLETE", f"the record has no attempt for {', '.join(missing)}")
        if not milestones.exists():
            raise Refusal("ACL-NOT-IN-LANE-LOG",
                          f"{milestones} is absent, so the probe's evidence is not in the lane's log")
        log = milestones.read_text(errors="replace")
        for line in lines:
            if line not in log:
                raise Refusal("ACL-NOT-IN-LANE-LOG",
                              f"the lane's log does not carry this probe line: {line[:120]}")
        for name, want in ATTEMPTS.items():
            _expect, got = seen[name]
            if want == "denied" and got == "allowed":
                raise Refusal("ACL-CROSS-WRITE-ALLOWED",
                              f"{name} was allowed: the log agent could write where it must not")
            if want == "allowed" and got == "denied":
                raise Refusal("ACL-REPLY-WRITE-DENIED",
                              f"{name} was refused: the log agent cannot write its own replies")
            if got != want:
                raise Refusal("ACL-INCOMPLETE", f"{name} recorded result={got}, which is neither allowed nor denied")
        if not any("verdict=OK" in l for l in lines):
            raise Refusal("ACL-PROBE-FAILED", "the probe's own verdict is not OK")
    except Refusal as refusal:
        print(str(refusal))
        return refusal.rc
    print("acl probe: logs/ refused create and append, replies/ allowed both, "
          f"and all {len(lines)} record lines are in the lane's log")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
