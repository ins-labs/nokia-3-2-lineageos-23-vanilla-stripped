#!/usr/bin/env python3
"""CHK-CLOCK-DOMAIN: every duration in the lane's record is a host delta, never a guest subtraction.

Plan row B9: "Host monotonic is only latency clock; guest timestamps never subtracted | check:
`clock-domain`"

A pass records two clocks and they do not run at the same rate: on the TCG lanes the guest clock
ran about 1.6x the host's, so a wait the host measured as 811 s sat beside guest uptimes 1295 s
apart. Subtracting guest timestamps to get a duration therefore produces a number that is wrong by
the ratio, and a settle that reads that way can never end.

The lane already writes what this needs, in the out dir:

  phase-clocks.tsv  `<host utc>\t<name>\t<phase>\t<guest uptime s>` - one row per milestone, the
                    host stamp and the guest clock side by side (milestone() in scripts/lib.sh)
  milestones.txt    `<host utc> <name> <detail>` - the human record, where a wait states itself as
                    "Ns of host wait"
  phases.txt        `<guest seconds>\t<name>` - the guest-derived boundary times

What is decided, and from what:

  CLOCK-NOT-RECORDED    there is no phase-clocks.tsv, or fewer than two rows with a host stamp, so
                        nothing in the record shows which clock a duration came from (exit 2)
  CLOCK-HOST-BACKWARDS  the host stamps are not non-decreasing: the host clock is the one clock that
                        may not move backwards, so a record that does is not a host record
  CLOCK-GUEST-SUBTRACTED a stated host wait equals the guest delta where the two clocks disagree:
                        the number came from the guest timestamps
  CLOCK-DURATION-MISMATCH a stated host wait matches neither the host delta nor the guest delta, so
                        the record does not say where it came from

Each refusal names the milestone pair it refused and what both clocks said, because the reader of
that line is whoever is debugging a settle.

usage: check_clock_domain.py <lane-dir>
exit 0 when every stated duration is a host delta, 1 when one is not, 2 when nothing can be decided.
"""
import re
import sys
from datetime import datetime
from pathlib import Path

STAMP = re.compile(r"^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})Z$")
WAIT = re.compile(r"(\d+(?:\.\d+)?)s of host wait")
TOLERANCE = 1.0


class Refusal(Exception):
    def __init__(self, code, detail, rc=1):
        super().__init__(f"FATAL CHK-CLOCK-DOMAIN {code}: {detail}")
        self.rc = rc


def epoch(stamp):
    m = STAMP.match(stamp)
    if not m:
        return None
    return datetime(*map(int, m.groups())).timestamp()


def read_clocks(path):
    rows = []
    for number, raw in enumerate(path.read_text(errors="replace").splitlines(), 1):
        if not raw.strip():
            continue
        parts = raw.split("\t")
        if len(parts) < 4:
            raise Refusal("CLOCK-NOT-RECORDED", f"phase-clocks.tsv line {number} has no four columns: {raw[:120]}", rc=2)
        at = epoch(parts[0].strip())
        if at is None:
            raise Refusal("CLOCK-NOT-RECORDED", f"phase-clocks.tsv line {number} has no host stamp: {raw[:120]}", rc=2)
        guest = None
        try:
            guest = float(parts[3].strip())
        except ValueError:
            guest = None          # "unobserved" is allowed: the guest clock is not the one under test
        rows.append({"line": number, "at": at, "stamp": parts[0].strip(), "name": parts[1].strip(),
                     "phase": parts[2].strip(), "guest": guest})
    return rows


def check_host_monotonic(rows):
    for before, after in zip(rows, rows[1:]):
        if after["at"] < before["at"]:
            raise Refusal("CLOCK-HOST-BACKWARDS",
                          f"{before['name']} at {before['stamp']} is followed by {after['name']} at "
                          f"{after['stamp']}: the host clock went backwards")


def find_pair(rows, index):
    """The row this milestone's host wait is measured from: the nearest earlier settle or boot row."""
    for row in reversed(rows[:index]):
        if row["name"].startswith(("settle-start", "settle-", "boot-completed")):
            return row
    return rows[0] if index > 0 else None


def check_waits(rows, milestones):
    checked = 0
    for line in milestones.read_text(errors="replace").splitlines():
        m = WAIT.search(line)
        if not m:
            continue
        stated = float(m.group(1))
        head = line.split()
        if len(head) < 2:
            continue
        name = head[1]
        index = next((i for i, r in enumerate(rows) if r["name"] == name), None)
        if index is None:
            continue
        start = find_pair(rows, index)
        if start is None:
            continue
        end = rows[index]
        host = end["at"] - start["at"]
        guest = None
        if start["guest"] is not None and end["guest"] is not None:
            guest = end["guest"] - start["guest"]
        pair = f"{start['name']} {start['stamp']} -> {name} {end['stamp']}"
        clocks = f"host delta {host:.0f}s, guest delta " + (f"{guest:.2f}s" if guest is not None else "unobserved")
        checked += 1
        if abs(stated - host) <= TOLERANCE:
            continue
        if guest is not None and abs(stated - guest) <= TOLERANCE and abs(guest - host) > TOLERANCE:
            raise Refusal("CLOCK-GUEST-SUBTRACTED",
                          f"{pair}: the record states {stated:.0f}s of host wait; {clocks} - that number is the "
                          "guest subtraction, not the host's own")
        raise Refusal("CLOCK-DURATION-MISMATCH",
                      f"{pair}: the record states {stated:.0f}s of host wait, which is neither the host delta "
                      f"nor the guest's ({clocks})")
    return checked


def main(argv):
    if not argv:
        print("usage: check_clock_domain.py <lane-dir>", file=sys.stderr)
        return 2
    lane = Path(argv[0])
    clocks = lane / "phase-clocks.tsv"
    milestones = lane / "milestones.txt"
    if not clocks.exists():
        print(f"FATAL CHK-CLOCK-DOMAIN CLOCK-NOT-RECORDED: {clocks} is absent: the lane recorded no host clock "
              "beside its guest clock, so no duration in it can be placed")
        return 2
    try:
        rows = read_clocks(clocks)
        if len(rows) < 2:
            raise Refusal("CLOCK-NOT-RECORDED",
                          f"{clocks} holds {len(rows)} stamped row(s); a duration needs two", rc=2)
        check_host_monotonic(rows)
        if not milestones.exists():
            raise Refusal("CLOCK-NOT-RECORDED", f"{milestones} is absent: nothing states a duration to decide", rc=2)
        checked = check_waits(rows, milestones)
    except Refusal as refusal:
        print(str(refusal))
        return refusal.rc
    print(f"clock domain: {len(rows)} host-stamped boundaries, host clock monotonic, "
          f"{checked} stated duration(s) are host deltas; no guest subtraction in the record")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
