#!/usr/bin/env python3
"""Materialise one lane directory for CHK-STREAM-GATE's proof: the gate's records, one case each.

The check reads the gate's own two records and the pass's milestone clock, so a case is a lane
directory holding exactly those, with one thing broken. The lines are copied from the formats
scripts/stream-gate.sh writes, including the stamp prefix on every line.

  usage: checks/fixtures/stream-gate/make_lane.py <dir> <case>

Cases: pass-control, pass-refused, no-host-line, no-guest-line, refusal-unexplained,
state-conflict, state-missing, ran-after-refusal, no-counter, stalled, counter-conflict,
clock-backwards, unparseable-line, missing-record.
"""
import sys
from pathlib import Path

HOST_LIVE = ('{stamp} HARNESS-STREAM-GATE host=live ok serial.log={serial}B(+{delta}) '
             'qemu-host.log={qhost}B hvc-console.log={hvc}B qemu_pid=4242')
HOST_GROWN = ('{stamp} HARNESS-STREAM-GATE host=live ok serial.log={serial}B grew since the previous '
              'gate check (prev={prev}B), quiet in the last 30s qemu-host.log={qhost}B '
              'hvc-console.log={hvc}B qemu_pid=4242')
HOST_DEAD = '{stamp} HARNESS-STREAM-GATE host=dead {reason}'
GUEST_LIVE = '{stamp} HARNESS-STREAM-GATE guest=live ok starts=1 ends=0 last_start_line=237'
GUEST_DEAD = '{stamp} HARNESS-STREAM-GATE guest=dead reason="no guest stream start marker in hvc-console.log yet (starts=0)"'
STATE = 'stream-gate host={host} guest={guest} restarts=0 checked_at={stamp} host:ok'

T1, T2, T3, T4 = ("2026-12-22T06:00:00Z", "2026-12-22T06:05:00Z",
                  "2026-12-22T06:10:00Z", "2026-12-22T06:20:00Z")
PHASES = ("host_utc\tmilestone\tphase\tguest_uptime_s\n"
          "2026-12-22T05:59:00Z\tvm-start\t\t0.0\n"
          "2026-12-22T06:01:00Z\tboot-completed\t\t612.4\n")


def build(case, root):
    host, guest, state = [], [], None
    phases = PHASES
    record = True

    if case == "pass-control":
        host = [HOST_LIVE.format(stamp=T1, serial=1024, delta=1024, qhost=64, hvc=48),
                HOST_LIVE.format(stamp=T2, serial=4096, delta=3072, qhost=128, hvc=96)]
        guest = [GUEST_LIVE.format(stamp=T1)]
        state = STATE.format(host="live", guest="live", stamp=T2)
    elif case == "pass-refused":
        host = [HOST_LIVE.format(stamp=T1, serial=1024, delta=1024, qhost=64, hvc=48),
                HOST_DEAD.format(stamp=T2, reason='reason="serial.log has not grown in 30s and not '
                                                   'since the previous gate check (prev=1024B now=1024B)"')]
        guest = [GUEST_LIVE.format(stamp=T1)]
        state = STATE.format(host="dead", guest="live", stamp=T2)
        phases = PHASES + "2026-12-22T06:01:30Z\tsettle-end\t\t2412.4\n"
        # the refusal is at 06:05 and the settle boundary at 06:01:30 is before it, so this passes
    elif case == "no-host-line":
        guest = [GUEST_LIVE.format(stamp=T1)]
        state = STATE.format(host="unknown", guest="live", stamp=T1)
    elif case == "no-guest-line":
        host = [HOST_LIVE.format(stamp=T1, serial=1024, delta=1024, qhost=64, hvc=48)]
        state = STATE.format(host="live", guest="unknown", stamp=T1)
    elif case == "refusal-unexplained":
        host = [HOST_LIVE.format(stamp=T1, serial=1024, delta=1024, qhost=64, hvc=48),
                HOST_DEAD.format(stamp=T2, reason='reason=""')]
        guest = [GUEST_LIVE.format(stamp=T1)]
        state = STATE.format(host="dead", guest="live", stamp=T2)
    elif case == "state-conflict":
        host = [HOST_LIVE.format(stamp=T1, serial=1024, delta=1024, qhost=64, hvc=48),
                HOST_LIVE.format(stamp=T2, serial=4096, delta=3072, qhost=128, hvc=96)]
        guest = [GUEST_LIVE.format(stamp=T1)]
        state = STATE.format(host="dead", guest="live", stamp=T2)
    elif case == "state-missing":
        host = [HOST_LIVE.format(stamp=T1, serial=1024, delta=1024, qhost=64, hvc=48)]
        guest = [GUEST_LIVE.format(stamp=T1)]
        state = None
    elif case == "ran-after-refusal":
        host = [HOST_LIVE.format(stamp=T1, serial=1024, delta=1024, qhost=64, hvc=48),
                HOST_DEAD.format(stamp=T2, reason='reason="serial.log has not grown in 30s"')]
        guest = [GUEST_LIVE.format(stamp=T1)]
        state = STATE.format(host="dead", guest="live", stamp=T2)
        phases = PHASES + "2026-12-22T06:30:00Z\tsettle-end\t\t2412.4\n"
    elif case == "no-counter":
        host = [HOST_LIVE.format(stamp=T1, serial=1024, delta=1024, qhost=64, hvc=48),
                "{stamp} HARNESS-STREAM-GATE host=live ok serial.log=4096B(+3072) "
                "qemu-host.log=128B qemu_pid=4242".format(stamp=T2)]
        guest = [GUEST_LIVE.format(stamp=T1)]
        state = STATE.format(host="live", guest="live", stamp=T2)
    elif case == "stalled":
        host = [HOST_LIVE.format(stamp=T1, serial=1024, delta=1024, qhost=64, hvc=48),
                HOST_LIVE.format(stamp=T2, serial=1024, delta=0, qhost=128, hvc=96)]
        guest = [GUEST_LIVE.format(stamp=T1)]
        state = STATE.format(host="live", guest="live", stamp=T2)
    elif case == "counter-conflict":
        host = [HOST_LIVE.format(stamp=T1, serial=1024, delta=1024, qhost=64, hvc=48),
                HOST_GROWN.format(stamp=T2, serial=1500, prev=1600, qhost=128, hvc=96)]
        guest = [GUEST_LIVE.format(stamp=T1)]
        state = STATE.format(host="live", guest="live", stamp=T2)
    elif case == "clock-backwards":
        host = [HOST_LIVE.format(stamp=T2, serial=1024, delta=1024, qhost=64, hvc=48),
                HOST_LIVE.format(stamp=T1, serial=4096, delta=3072, qhost=128, hvc=96)]
        guest = [GUEST_LIVE.format(stamp=T1)]
        state = STATE.format(host="live", guest="live", stamp=T1)
    elif case == "unparseable-line":
        host = ["HARNESS-STREAM-GATE host=live ok serial.log=1024B(+1024) qemu-host.log=64B "
                "hvc-console.log=48B qemu_pid=4242",
                HOST_LIVE.format(stamp=T2, serial=4096, delta=3072, qhost=128, hvc=96)]
        guest = [GUEST_LIVE.format(stamp=T1)]
        state = STATE.format(host="live", guest="live", stamp=T2)
    elif case == "missing-record":
        record = False
    else:
        raise SystemExit(f"unknown case {case!r}")

    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    if record:
        (root / "stream-gate.log").write_text("\n".join(host + guest) + "\n")
    if state is not None:
        (root / "stream-gate.state").write_text(state + "\n")
    (root / "phase-clocks.tsv").write_text(phases)
    return root


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    print(build(sys.argv[2], sys.argv[1]))
