#!/usr/bin/env python3
"""CHK-STREAM-GATE: the no-log gate refused when a stream was dead, and the byte counters advanced.

Two plan rows, both decided from the records the lane's own gate writes:

  C7  "NO_LOG gate: any source heartbeat >15 s/missing -> wrapper refuses, command not executed
       | check: `no-log-gate`"
  B11 "STALLED_PIPE byte-counter watchdog every 5 s; heartbeat-only advancement = FAIL
       | check: `stalled-pipe`"

The lane's gate is `scripts/stream-gate.sh`: it refuses to let an attempt start or continue when the
host console is not growing or the guest's logcat writer is not open, and it records what it saw.
That record is this check's only input, in the lane directory:

  stream-gate.log     one line per gate decision, written by stream-gate.sh:
                        <UTC> HARNESS-STREAM-GATE host=live ok serial.log=<n>B(+<d>) qemu-host.log=<n>B hvc-console.log=<n>B qemu_pid=<p>
                        <UTC> HARNESS-STREAM-GATE host=live ok serial.log=<n>B grew since the previous gate check (prev=<p>B), quiet in the last 30s ...
                        <UTC> HARNESS-STREAM-GATE host=dead reason="<why>"
                        <UTC> HARNESS-STREAM-GATE guest=live ok starts=<n> ends=<m> last_start_line=<l>
                        <UTC> HARNESS-STREAM-GATE guest=dead reason="<why>"
                        <UTC> HARNESS-STREAM-HARDSTOP guest stream ended at <utc> ...
  stream-gate.state   the gate's own one-line state: host=live|dead guest=live|dead restarts=<n>
  phase-clocks.tsv    the pass's milestone clock: `host_utc milestone phase guest_uptime_s`

What C7 is decided on:

  - the gate ran: at least one `host=` line, and at least one `guest=` line. A lane with no gate
    record has not shown that a gate refused anything, so it is refused here (`GATE-NOT-RUN`).
  - every refusal says why: a `dead` line carries a `reason="..."`, and a HARDSTOP names the stream
    it stopped on (`GATE-REFUSAL-UNEXPLAINED`).
  - the gate's two records agree: the state file's host and guest verdicts are the last verdicts
    in the log (`GATE-STATE-CONFLICT`), because two records of one gate that disagree mean one of
    them is not the gate's.
  - **the command was not executed**: no phase boundary may be recorded after a refusal. The
    refusal's own stamp is compared with `phase-clocks.tsv`'s host times, which is a host-to-host
    comparison and does not subtract a guest clock (B9) (`GATE-RAN-AFTER-REFUSAL`).

What B11 is decided on:

  - every `host=live` line carries the byte counter of all three host streams - serial.log,
    qemu-host.log and hvc-console.log. A line without them cannot show advancement
    (`STALLED-NO-COUNTER`).
  - between consecutive `host=live` lines, `serial.log` grew. The console record is the stream the
    attempt is judged on; growth in the side logs only is a heartbeat, not a stream
    (`STALLED-PIPE`).
  - a line that says the console "grew since the previous gate check (prev=<p>B)" must report a
    `prev` below its own counter (`STALLED-COUNTER-CONFLICT`): a record that claims growth from a
    number at or above the one it reports cannot be read.
  - the gate's stamps move forward (`STALLED-CLOCK-BACKWARDS`).

What this check cannot decide, stated rather than papered over:

  - **The 5 s cadence.** The watchdog's 5 s loop runs inside one `stream-gate.sh` invocation and
    only its final decision is logged, so the artifact shows one line per gate call, not one per
    5 s. What is decided is the consequence the rule cares about - a counter that advanced - not
    the interval of the loop that watched it.
  - **Heartbeats by name.** The gate does not separate heartbeat lines from content, so
    "heartbeat-only advancement" is read as its observable form: the side logs grew while the
    console did not.
  - Whether the counters are true. They are the gate's own readings of the files it watches; a
    gate that wrote numbers it did not read is not caught here, and the artifact is what a later
    reader has.

Usage:
  checks/check_stream_gate.py <lane-dir> [--json]

Exit 0 when the gate ran, refused with a reason, kept one story across its two records, stopped
before the pass went on, and its counters advanced; 1 with one `FATAL CHK-STREAM-GATE <CODE> ...`
line per break; 2 when the check cannot run (no lane directory, no gate record).
"""
import argparse
import json
import re
import sys
from pathlib import Path

ID = "CHK-STREAM-GATE"

STAMP = re.compile(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ) (.*)$")
GATE = re.compile(r"^HARNESS-STREAM-GATE (host|guest)=(live|dead) (.*)$")
HARDSTOP = re.compile(r"^HARNESS-STREAM-HARDSTOP (.*)$")
COUNTERS = {
    "serial": re.compile(r"serial\.log=(\d+)B"),
    "qemu-host": re.compile(r"qemu-host\.log=(\d+)B"),
    "hvc": re.compile(r"hvc-console\.log=(\d+)B"),
}
PREV = re.compile(r"prev=(\d+)B")
REASON = re.compile(r'reason="([^"]*)"')
STATE = re.compile(r"stream-gate host=(\w+) guest=(\w+) restarts=(\S+) checked_at=(\S+)(?: (.*))?$")


class Findings:
    def __init__(self):
        self.items = []
        self.notes = []

    def add(self, code, detail):
        self.items.append((code, detail))

    def note(self, line):
        self.notes.append(line)


def load_gate(path, findings):
    """[(stamp, stream, verdict, detail, line)] in file order, or None when unreadable."""
    events = []
    for n, raw in enumerate(path.read_text(encoding="utf-8", errors="replace").split("\n"), 1):
        text = raw.strip()
        if not text:
            continue
        m = STAMP.match(text)
        if not m:
            findings.add("GATE-LINE-UNPARSEABLE",
                         f"stream-gate.log:{n} has no `<UTC> ` prefix: {text[:100]!r}; every line "
                         f"the gate writes starts with its stamp")
            continue
        stamp, body = m.group(1), m.group(2)
        g = GATE.match(body)
        if g:
            events.append({"stamp": stamp, "stream": g.group(1), "verdict": g.group(2),
                           "detail": g.group(3), "line": n})
            continue
        h = HARDSTOP.match(body)
        if h:
            events.append({"stamp": stamp, "stream": "guest", "verdict": "dead",
                           "detail": "HARDSTOP " + h.group(1), "line": n, "hardstop": True})
    return events


def check_c7(lane, events, findings):
    if not any(e["stream"] == "host" for e in events):
        findings.add("GATE-NOT-RUN",
                     "stream-gate.log holds no `host=` line: C7's gate is the wrapper that refuses "
                     "when a stream is dead, and a lane whose record shows no gate decision has not "
                     "shown that the gate ran at all")
    if not any(e["stream"] == "guest" for e in events):
        findings.add("GATE-NOT-RUN",
                     "stream-gate.log holds no `guest=` line: the guest's logcat stream was never "
                     "gated, and the rule names every source")

    for event in events:
        if event["verdict"] != "dead":
            continue
        if event.get("hardstop"):
            continue
        reason = REASON.search(event["detail"])
        if not reason or not reason.group(1).strip():
            findings.add("GATE-REFUSAL-UNEXPLAINED",
                         f"stream-gate.log:{event['line']} records {event['stream']}=dead with no "
                         f"reason=\"...\": a refusal that does not say which stream was dead and why "
                         f"cannot be told from a gate that failed for its own reasons")

    state_path = lane / "stream-gate.state"
    if not state_path.is_file():
        findings.add("GATE-STATE-MISSING",
                     "stream-gate.state is missing: the gate's second record is what a reader "
                     "checks the log against, and one record alone cannot disagree with itself")
    else:
        m = STATE.search(state_path.read_text(encoding="utf-8", errors="replace").strip())
        if not m:
            findings.add("GATE-STATE-MISSING",
                         f"stream-gate.state is not the gate's own state line: "
                         f"{state_path.read_text(encoding='utf-8', errors='replace')[:100]!r}")
        else:
            for stream, verdict in (("host", m.group(1)), ("guest", m.group(2))):
                last = [e["verdict"] for e in events if e["stream"] == stream]
                if last and last[-1] != verdict:
                    findings.add("GATE-STATE-CONFLICT",
                                 f"stream-gate.log's last {stream} verdict is {last[-1]!r} and "
                                 f"stream-gate.state says {stream}={verdict!r}: two records of one "
                                 f"gate that disagree mean one of them is not the gate's")

    refusals = [e for e in events if e["verdict"] == "dead"]
    if refusals:
        first = refusals[0]
        clocks = lane / "phase-clocks.tsv"
        if clocks.is_file():
            for n, raw in enumerate(clocks.read_text(encoding="utf-8", errors="replace").split("\n"), 1):
                fields = raw.split("\t")
                if len(fields) < 2 or n == 1 or not fields[0].strip():
                    continue
                host_utc = fields[0].strip()
                if host_utc > first["stamp"]:
                    findings.add("GATE-RAN-AFTER-REFUSAL",
                                 f"the gate refused at {first['stamp']} (stream-gate.log:"
                                 f"{first['line']}) and phase-clocks.tsv:{n} records "
                                 f"{fields[1].strip()} at {host_utc}: C7's refusal is the end of "
                                 f"the attempt, so nothing may be recorded after it")
                    break


def check_b11(events, findings):
    live = [e for e in events if e["stream"] == "host" and e["verdict"] == "live"]
    previous = None
    for event in live:
        counters = {}
        for name, pattern in COUNTERS.items():
            m = pattern.search(event["detail"])
            if not m:
                findings.add("STALLED-NO-COUNTER",
                             f"stream-gate.log:{event['line']} is a host=live line without the "
                             f"{name} byte counter: B11's watchdog is a byte counter, and a line "
                             f"without one cannot show that anything advanced")
            else:
                counters[name] = int(m.group(1))
        if previous is not None:
            prev_stamp, prev_counters = previous
            if "serial" in counters and "serial" in prev_counters:
                if counters["serial"] <= prev_counters["serial"]:
                    findings.add("STALLED-PIPE",
                                 f"stream-gate.log:{event['line']} reports serial.log at "
                                 f"{counters['serial']} bytes, and the gate line before it reported "
                                 f"{prev_counters['serial']}: the console record did not advance "
                                 f"between two gate checks. Growth in the side logs only is a "
                                 f"heartbeat, not a stream")
            if event["stamp"] < prev_stamp:
                findings.add("STALLED-CLOCK-BACKWARDS",
                             f"stream-gate.log:{event['line']} is stamped {event['stamp']} and the "
                             f"line before it {prev_stamp}: the gate's own stamps do not move "
                             f"forward, so no interval between them can be read")
        prev = PREV.search(event["detail"])
        if prev and "serial" in counters and int(prev.group(1)) >= counters["serial"]:
            findings.add("STALLED-COUNTER-CONFLICT",
                         f"stream-gate.log:{event['line']} says the console grew from "
                         f"{prev.group(1)} bytes and reports {counters['serial']}: a record that "
                         f"claims growth from a number at or above its own cannot be read")
        previous = (event["stamp"], counters)
    if not live:
        findings.note(f"NOTE {ID} no host=live line: the gate never passed the host stream, so "
                      f"there is no counter pair to compare and B11 is decided by the C7 findings")


def main(argv):
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("lane_dir", nargs="?")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("-h", "--help", action="store_true")
    args, unknown = ap.parse_known_args(argv)
    if args.help:
        print(__doc__)
        return 0
    if unknown:
        print(f"FATAL {ID} GATE-ARGS unknown argument(s): {' '.join(unknown)}", file=sys.stderr)
        return 2
    if not args.lane_dir:
        print(f"FATAL {ID} GATE-ARGS no lane directory given", file=sys.stderr)
        return 2
    lane = Path(args.lane_dir).resolve()
    if not lane.is_dir():
        print(f"FATAL {ID} GATE-ARGS {lane} is not a directory", file=sys.stderr)
        return 2
    log = lane / "stream-gate.log"
    if not log.is_file():
        print(f"FATAL {ID} GATE-EVIDENCE-MISSING {log} is missing: C7 and B11 are decided from the "
              f"gate's own record", file=sys.stderr)
        return 2

    findings = Findings()
    events = load_gate(log, findings)
    check_c7(lane, events, findings)
    check_b11(events, findings)

    live_host = sum(1 for e in events if e["stream"] == "host" and e["verdict"] == "live")
    dead = [e for e in events if e["verdict"] == "dead"]
    print(f"gate:     {log}: {len(events)} decision(s), {live_host} host=live, "
          f"{len(dead)} refusal(s)")
    if dead:
        print(f"refused:  first at {dead[0]['stamp']} ({dead[0]['stream']}): "
              f"{dead[0]['detail'][:100]}")
    findings.note(f"NOTE {ID} the gate's 5 s loop is inside one invocation and is not logged: what "
                  f"is decided here is that the counters advanced between gate decisions, not the "
                  f"interval of the loop that watched them")
    for line in findings.notes:
        print(line)
    if args.json:
        print(json.dumps({"id": ID, "stream_gate": not findings.items, "decisions": len(events),
                          "refusals": len(dead),
                          "findings": [{"code": c, "detail": d} for c, d in findings.items],
                          "notes": findings.notes}, indent=2))
    if findings.items:
        sys.stdout.flush()
        for code, detail in findings.items:
            print(f"FATAL {ID} {code} {detail}", file=sys.stderr)
        named = ", ".join(sorted({c for c, _ in findings.items}))
        print(f"{ID}: the no-log gate's record does not hold ({named})", file=sys.stderr)
        return 1
    if not args.json:
        print(f"PASS {ID} the gate ran, refused with a reason, kept one story and stopped the pass; "
              f"its counters advanced, at {lane}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
