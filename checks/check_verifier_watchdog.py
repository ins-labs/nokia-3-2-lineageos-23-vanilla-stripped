#!/usr/bin/env python3
"""CHK-VERIFIER-WATCHDOG: a verifier that stopped breathing is a FAIL, not a slow lane.

Plan row B10 (`moos-labs/gsi-boot-review`, RULES.md at fc1d9764):

  "Verifier crash = FAIL; watchdog `verifier.alive` age >20 s or PID dead = FAIL/kill"

The row names two facts and no artefact. The verifier writes a heartbeat line as it runs and the
lane keeps the pid it started; `checks/capture_watchdog.sh` turns both into one series, so this
check decides on the record rather than on a running process, and the same capture decides the same
way after the run is gone.

    # watchdog capture: dir=<path> pid=<n|missing> pid_alive=<yes|no|unknown> lines=<n>
    <utc>

What it decides, in the order the row gives:

  - **WATCHDOG-PID-DEAD**: the capture carries a pid and it is not alive. A verifier that is gone is
    a FAIL whatever its last heartbeat said - a heartbeat can be the last thing a dying process
    writes.
  - **WATCHDOG-STALE**: the last heartbeat is older than `--max-age` (20 s). The row's number, and
    the one a lane is judged on.
  - **WATCHDOG-GAP**: two heartbeats more than `--max-age` apart, inside a run that otherwise
    looked alive. A verifier that went quiet for a minute and came back has crashed and been
    restarted, or has been wedged and released; both are the row's business even though the final
    heartbeat is fresh.
  - **WATCHDOG-NOT-RECORDED**: no heartbeat at all, exit 2. Not a pass: a lane with no verifier
    record cannot be said to have had a verifier.

`--now` exists because the check is also run against a finished lane's record, where "now" is the
end of the run and not the wall clock. Without it, an old capture would read as stale forever, which
is the check being wrong about time rather than the lane being wrong about liveness.

Exit: 0 alive and current, 1 refused, 2 nothing to judge.
"""
import sys
from datetime import datetime, timedelta, timezone

ID = "CHK-VERIFIER-WATCHDOG"
MAX_AGE_S = 20.0


def parse_stamp(text):
    return datetime.strptime(text[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)


def main(argv):
    path = None
    max_age = MAX_AGE_S
    now = None
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ("-h", "--help"):
            print(__doc__)
            return 0
        if a in ("--max-age", "--now"):
            i += 1
            if i >= len(argv):
                print(f"FATAL {ID} WATCHDOG-ARGS {a} needs a value", file=sys.stderr)
                return 2
            if a == "--max-age":
                max_age = float(argv[i])
            else:
                try:
                    now = parse_stamp(argv[i])
                except ValueError:
                    print(f"FATAL {ID} WATCHDOG-ARGS --now {argv[i]!r} is not a UTC stamp",
                          file=sys.stderr)
                    return 2
        elif a.startswith("-"):
            print(f"FATAL {ID} WATCHDOG-ARGS unknown argument {a!r}", file=sys.stderr)
            return 2
        elif path is None:
            path = a
        else:
            print(f"FATAL {ID} WATCHDOG-ARGS more than one capture given", file=sys.stderr)
            return 2
        i += 1
    if path is None:
        print(f"FATAL {ID} WATCHDOG-ARGS no capture given", file=sys.stderr)
        return 2
    try:
        text = sys.stdin.read() if path == "-" else open(path, encoding="utf-8").read()
    except OSError as exc:
        print(f"FATAL {ID} WATCHDOG-CAPTURE {path}: {exc}", file=sys.stderr)
        return 2

    header, stamps = {}, []
    for line in text.split("\n"):
        if line.startswith("# watchdog capture:"):
            for part in line.split(None, 3)[3].split():
                if "=" in part:
                    k, v = part.split("=", 1)
                    header[k] = v
        elif line[:2] == "20" and len(line) >= 19:
            try:
                stamps.append(parse_stamp(line.strip()))
            except ValueError:
                print(f"FATAL {ID} WATCHDOG-CAPTURE unparseable stamp {line[:40]!r}",
                      file=sys.stderr)
                return 2
    stamps.sort()

    findings = []
    if header.get("pid_alive") == "no":
        findings.append(f"FAIL {ID} WATCHDOG-PID-DEAD the capture names pid {header.get('pid')} "
                        f"and it is not alive: a verifier that is gone is a FAIL whatever its last "
                        f"heartbeat said")
    if not stamps:
        print(f"FAIL {ID} WATCHDOG-NOT-RECORDED the capture holds no heartbeat: a lane with no "
              f"verifier record cannot be said to have had a verifier")
        return 2

    end = now or stamps[-1]
    age = (end - stamps[-1]).total_seconds()
    if age > max_age:
        findings.append(f"FAIL {ID} WATCHDOG-STALE the last heartbeat is {age:.0f}s old at "
                        f"{end:%Y-%m-%dT%H:%M:%SZ}, against a {max_age:g}s bound: the verifier was "
                        f"not breathing when this lane was judged")
    for prev, nxt in zip(stamps, stamps[1:]):
        gap = (nxt - prev).total_seconds()
        if gap > max_age:
            findings.append(f"FAIL {ID} WATCHDOG-GAP no heartbeat between {prev:%H:%M:%SZ} and "
                            f"{nxt:%H:%M:%SZ}, {gap:.0f}s at a {max_age:g}s bound: the verifier "
                            f"stopped and came back, or was wedged and released")

    for line in findings:
        print(line)
    if findings:
        return 1
    widest = max([(b - a).total_seconds() for a, b in zip(stamps, stamps[1:])] or [0.0])
    print(f"PASS: {ID} {len(stamps)} heartbeat(s), last {age:.0f}s before the judged moment, "
          f"widest gap {widest:.0f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
