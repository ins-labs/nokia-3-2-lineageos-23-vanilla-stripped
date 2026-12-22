#!/usr/bin/env python3
"""CHK-PUSH-MISS: one missed feed push is an INFRA_FAIL, a second in a row halts the pass.

Plan row C4: "Single missed push = INFRA_FAIL, halt only second consecutive | check:
`push-miss-count`"

The lane publishes its feed branch every interval from `scripts/lib.sh` (live_publish ->
push_feed). Every attempt is appended to the lane's own live-push.log:

  <utc> pushed console=<n> logcat=<n> host=<n> bytes
  <utc> HARNESS-LIVELOG-FAILED <run> push rejected or timed out
  <utc> HARNESS-PUSH-INFRA-FAIL <run> miss=1 consecutive=1 rule=C4 action=continue push=feed-branch
  <utc> HARNESS-PUSH-HALT <run> miss=2 consecutive=2 rule=C4 action=halt push=feed-branch

and a halt also leaves live-state/push-halt for the pass's watcher. The classified line is what
makes the record readable on its own: `action=continue` says the pass kept going after one miss,
`action=halt` says it stopped after two. This is not B15's Loki push - that one is loki-push.log
with its own marker - so the two never stand in for each other.

What is decided, and from what:

  PUSH-NOT-RECORDED       no live-push.log: the lane published nothing and recorded nothing
                          (exit 2)
  PUSH-RECORD-MALFORMED   a line carries no UTC stamp, or a classified line has no counter
  PUSH-INFRA-FAIL-UNMARKED a failed push has no classified line under it, so a reader cannot tell
                          a single miss from a stop
  PUSH-COUNTER-WRONG      the consecutive counter does not follow the attempts: a success resets
                          it to 0, a failure adds one
  PUSH-HALTED-ON-FIRST    a halt after one miss: the plan halts on the second
  PUSH-HALT-MISSING       two consecutive failures and no halt, so the pass ran on with no live
                          record of itself
  PUSH-HALT-UNPROVOKED    a halt marker with no halt line behind it, so something stopped the
                          pass that the record does not explain
  PUSH-HALT-MARKER-MISSING a halt line without live-state/push-halt, so the watcher never stopped
                          the pass

usage: check_push_miss.py <lane-dir>
exit 0 when the record holds, 1 when it does not, 2 when there is nothing to decide.
"""
import re
import sys
from pathlib import Path

STAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


class Refusal(Exception):
    def __init__(self, code, detail, rc=1):
        super().__init__(f"FATAL CHK-PUSH-MISS {code}: {detail}")
        self.rc = rc


def classify(lines):
    """Walk the record in order, checking the counter and that every failure is classified."""
    expected = 0
    peak = 0
    pending_failure = None   # a HARNESS-LIVELOG-FAILED still waiting for its classified line
    halts = []
    for number, raw in enumerate(lines, 1):
        line = raw.strip()
        if not line:
            continue
        head = line.split(" ", 1)[0]
        if not STAMP.match(head):
            raise Refusal("PUSH-RECORD-MALFORMED", f"line {number} has no UTC stamp: {line[:120]}")
        if "HARNESS-PUSH-INFRA-FAIL" in line or "HARNESS-PUSH-HALT" in line:
            m = re.search(r"miss=(\d+) consecutive=(\d+)", line)
            if not m:
                raise Refusal("PUSH-RECORD-MALFORMED", f"line {number} has no miss/consecutive counter: {line[:140]}")
            got = int(m.group(2))
            if got != expected:
                raise Refusal("PUSH-COUNTER-WRONG",
                              f"line {number} says consecutive={got} but the attempts before it make it {expected}")
            kind = "halt" if "HARNESS-PUSH-HALT" in line else "infra"
            if pending_failure is None:
                raise Refusal("PUSH-RECORD-MALFORMED",
                              f"line {number} classifies a failure that is not above it: {line[:140]}")
            pending_failure = None
            if kind == "halt":
                if got < 2:
                    raise Refusal("PUSH-HALTED-ON-FIRST",
                                  f"line {number} halts the pass at consecutive={got}; C4 halts on the second")
                halts.append(number)
            continue
        if "HARNESS-LIVELOG-FAILED" in line:
            if pending_failure is not None:
                raise Refusal("PUSH-INFRA-FAIL-UNMARKED",
                              f"line {pending_failure} failed and line {number} failed again with no classified "
                              "line between them, so a reader cannot tell a miss from a stop")
            expected += 1
            peak = max(peak, expected)
            pending_failure = number
            continue
        if " pushed " in line:
            expected = 0
            continue
    if pending_failure is not None:
        raise Refusal("PUSH-INFRA-FAIL-UNMARKED",
                      f"line {pending_failure} failed and no classified line follows it")
    return peak, halts


def main(argv):
    if not argv:
        print("usage: check_push_miss.py <lane-dir>", file=sys.stderr)
        return 2
    lane = Path(argv[0])
    record = lane / "live-push.log"
    marker = lane / "live-state" / "push-halt"
    if not record.exists():
        print(f"FATAL CHK-PUSH-MISS PUSH-NOT-RECORDED: {record} is absent: the lane recorded no feed push")
        return 2
    lines = record.read_text(errors="replace").splitlines()
    if not [l for l in lines if l.strip()]:
        print(f"FATAL CHK-PUSH-MISS PUSH-NOT-RECORDED: {record} is empty")
        return 2
    try:
        peak, halts = classify(lines)
        if peak >= 2 and not halts:
            raise Refusal("PUSH-HALT-MISSING",
                          f"{peak} consecutive pushes failed and no halt is recorded, so the pass ran on "
                          "with no live record of itself")
        if marker.exists() and not halts:
            raise Refusal("PUSH-HALT-UNPROVOKED",
                          f"{marker} exists and the record has no halt line, so the stop is unexplained")
        if halts and not marker.exists():
            raise Refusal("PUSH-HALT-MARKER-MISSING",
                          f"line {halts[0]} halts the pass and {marker} is absent, so the watcher never saw it")
    except Refusal as refusal:
        print(str(refusal))
        return refusal.rc
    pushes = sum(1 for l in lines if " pushed " in l)
    print(f"feed push: {pushes} pushed, peak consecutive misses {peak}, "
          f"{len(halts)} halt line(s), marker {'present' if marker.exists() else 'not needed'}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
