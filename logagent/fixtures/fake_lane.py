#!/usr/bin/env python3
"""A stand-in for the lane: it writes the captures the forwarders tail, and its own pgid.

Not the real pass — the real one boots QEMU.  This exists so the supervisor, the forwarders,
the guest console loop and the alert-then-kill path can be proved end to end without a guest.
It writes, in the shape the real lane writes them:

    captures/serial.log        the guest console, with logcat/dmesg/tombstone lines in it
    captures/qemu.raw.log      QEMU's own -D trace
    captures/actions.feed      the step's tee
    captures/heartbeat.feed    STATE/EVENTS
    captures/loki.feed         the push result

usage: fake_lane.py --captures <dir> --pgid-file <path> [--no-guest] [--tick 1.0]
"""
import argparse
import os
import signal
import sys
import time

ap = argparse.ArgumentParser()
ap.add_argument("--captures", required=True)
ap.add_argument("--pgid-file", required=True)
ap.add_argument("--no-guest", action="store_true", help="write no guest console lines at all")
ap.add_argument("--no-ready", action="append", default=[],
                help="do not write this source's capture-readiness record")
ap.add_argument("--qemu-raw-in", default="",
                help="where QEMU's own -D trace goes (the file the qemu forwarder tails); the "
                     "real pass writes it, this stand-in writes one line so the handover can tell "
                     "a captured QEMU trace from a branch that only carries the preflight heartbeat")
ap.add_argument("--no-dmesg-ready", action="store_true",
                help="do not claim dmesg readiness: the shape of a guest that never reaches "
                     "sys.boot_completed, which is every failing lane")
ap.add_argument("--no-qemu-raw", action="store_true",
                help="do not write QEMU's raw trace: a QEMU-shaped stub owns that file")
ap.add_argument("--tick", type=float, default=1.0)
ap.add_argument("--console-delay", type=float, default=0.0,
                help="create serial.log this many seconds after start, the way the real pass "
                     "does when the log agent starts before the boot")
a = ap.parse_args()

os.makedirs(a.captures, exist_ok=True)
os.setsid()                      # the lane's own process group, which the supervisor kills
with open(a.pgid_file, "w") as f:
    f.write(str(os.getpgid(0)))

for _src in ("actions", "heartbeat", "loki"):
    if _src not in a.no_ready:
        with open(os.path.join(a.captures, f"{_src}.feed.ready"), "w") as _f:
            _f.write(f"CAPTURE-READY src={_src} transport=fake-lane pid={os.getpid()} "
                     f"after_boot=yes\n")

# The real lane starts the log agent before the pass, so the console file does not exist for the
# first minutes of the lane. A case that opens it immediately cannot see that shape at all.
if a.console_delay:
    time.sleep(a.console_delay)

def qemu_raw(line):
    """QEMU's own trace, where the forwarder tails it. Written every tick, because the preflight
    recreates the in/ directory after the lane starts and a single line would be lost with it."""
    if not a.qemu_raw_in:
        return
    try:
        os.makedirs(os.path.dirname(a.qemu_raw_in), exist_ok=True)
        with open(a.qemu_raw_in, "a") as f:
            f.write(line + "\n")
    except OSError:
        pass

qemu_raw("qemu: vcpu 0 tick=0 qmp query-status running")

console = open(os.path.join(a.captures, "serial.log"), "a", buffering=1)
qemu = open(os.path.join(a.captures, "qemu.raw.log"), "a", buffering=1)
actions = open(os.path.join(a.captures, "actions.feed"), "a", buffering=1)
heartbeat = open(os.path.join(a.captures, "heartbeat.feed"), "a", buffering=1)
loki = open(os.path.join(a.captures, "loki.feed"), "a", buffering=1)

STOP = False


def on_term(signum, frame):
    global STOP
    STOP = True


signal.signal(signal.SIGTERM, on_term)
i = 0
while not STOP:
    i += 1
    if not a.no_guest and i == 1:
        _sources = [("logcat", "after_boot=no emitter=harness-live-logcat.sh"),
                    ("dmesg", "after_boot=yes boot_marker=sys.boot_completed"),
                    ("tombstone-anr", "after_boot=yes looked_at=/data/tombstones,/data/anr found=0")]
        if a.no_dmesg_ready:
            # the shape the real guest script writes when sys.boot_completed never reads 1: the
            # source says so itself, with the bound it waited
            _sources = [x for x in _sources if x[0] != "dmesg"]
            console.write("HARNESS-GUEST-SRC dmesg GUEST-NOT-READY src=dmesg transport=console "
                          "reason=\"sys.boot_completed never read 1 in 720s; a pre-boot kernel "
                          "line is not readiness\" waited_s=720\n")
        for _src, _extra in _sources:
            console.write(f"HARNESS-GUEST-SRC {_src} GUEST-READY src={_src} "
                          f"transport=console {_extra}\n")
    if not a.no_guest:
        console.write(f"[{i:6d}.000000] kernel: binder: {i}:{i} transaction ok\n")
        console.write(f"I/ActivityManager: Start proc {1200 + i}:com.android.settings/u0a87\n")
        if i % 7 == 0:
            console.write("watcher: /data/anr unchanged\n")
    if not a.no_qemu_raw:
        qemu.write(f"qemu: vcpu 0 tick={i} qmp query-status running\n")
        qemu_raw(f"qemu: vcpu 0 tick={i} qmp query-status running")
    actions.write(f"ACTION id=A-{i:04d} step=STEP-06\n")
    heartbeat.write(f"LANE phase=boot tick={i}\n")
    loki.write(f"loki: push ok run tick={i}\n")
    time.sleep(a.tick)
console.write("LANE exit\n")
sys.exit(0)
