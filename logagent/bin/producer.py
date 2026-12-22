#!/usr/bin/env python3
"""One log source of one attempt: the only writer of its local log and of its
log branch (§15.6 single writer).

Writes `seq=<n> off=<n> ts=<ISO8601 UTC> mono=<host-monotonic> src=<source> ...`
lines, flushes and fsyncs every line, emits a HEARTBEAT every 10 s (seq still
advances, so silence is impossible unless the capture is dead), and pushes
`logs/<run>/<source>` on every heartbeat / 64 KiB / 60 s — whichever first.
"""
import argparse
import json
import os
import signal
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gitutil import BranchWriter, iso, mono

SYNTH = {
    "serial-hvc1": ["Linux version 6.1.0-gsi (android-build@abfarm)", "Booting Linux on physical CPU 0x0",
                    "[    0.000000] Machine model: linux,dummy-virt"],
    "logcat": ["I/ActivityManager: Start proc 1201:com.android.settings/u0a87 for activity",
               "D/SurfaceFlinger: frame 120 vsync 3312", "I/Displayed com.android.settings/.Settings +2s120ms",
               "I/InputDispatcher: focus gained by com.android.settings"],
    "dmesg": ["[  120.3301] binder: 1201:1201 transaction ok", "[  121.0021] cpu 1 pid 0 comm swapper/1",
              "[  122.4410] mmc0: card present, 119 GiB"],
    "tombstone-anr": ["watcher: /data/anr unchanged", "watcher: no new trace files"],
    "qemu": ["qemu: vcpu 0 thread started", "qemu: qmp query-status running", "qemu: monitor connected"],
    "actions": [],
    "heartbeat": [],
    "loki": ["loki: push ok run", "loki: push ok run"],
}
STOP = False


def on_term(signum, frame):
    global STOP
    STOP = True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--run", required=True)
    ap.add_argument("--source", required=True)
    ap.add_argument("--tail", default=None, help="source whose input is a file this process tails")
    ap.add_argument("--payload-every", type=float, default=1.2)
    ap.add_argument("--heartbeat-s", type=float, default=10.0)
    ap.add_argument("--push-every-s", type=float, default=10.0)
    ap.add_argument("--stall", action="store_true", help="test only: heartbeats, no payload")
    a = ap.parse_args()

    signal.signal(signal.SIGTERM, on_term)
    cfg = json.load(open(os.path.join(a.work, "config.json")))
    src = a.source
    log_dir = cfg["log_dir"]
    os.makedirs(log_dir, exist_ok=True)
    path = os.path.join(log_dir, f"{src}.log")
    seq, off, payload_seq = 0, 0, 0
    if os.path.exists(path):
        data = open(path, "rb").read()
        off = len(data)
        lines = data.decode().splitlines()
        if lines:
            seq = int(lines[-1].split("seq=")[1].split()[0])
    f = open(path, "a", buffering=1)
    writer = BranchWriter(cfg["attempt"], f"logs/{a.run}/{src}",
                          f"pusher+{src}", f"pusher+{src}@attempt.local")
    failures = os.path.join(cfg["out"], "push-failures.jsonl")

    def emit(text):
        nonlocal seq, off
        seq += 1
        rec = (f"seq={seq} off={off} ts={iso()} mono={mono():.3f} src={src} {text}\n")
        f.write(rec)
        f.flush()
        os.fsync(f.fileno())
        off += len(rec.encode())

    def push():
        data = open(path, "rb").read()
        r = writer.commit({f"{src}.log": data},
                          f"log {a.run} {src} seq={seq} bytes={len(data)} mono={mono():.3f}")
        if not r["ok"]:
            with open(failures, "a") as fh:
                fh.write(json.dumps({"utc": iso(), "source": src, "kind": "push-failed",
                                     "stderr": r["stderr"]}) + "\n")

    tail_f = open(a.tail, "r") if a.tail else None
    tail_pos = 0
    last_heartbeat = 0.0
    last_push = 0.0
    last_payload = 0.0
    i = 0
    t0 = time.monotonic()
    emit("START capture-ready")
    push()
    last_push = time.monotonic()
    while not STOP:
        now = time.monotonic()
        if tail_f is not None:
            tail_f.seek(tail_pos)
            chunk = tail_f.read()
            tail_pos = tail_f.tell()
            for line in chunk.splitlines():
                if line.strip():
                    emit(line)
        elif not a.stall and now - last_payload >= a.payload_every:
            emit(SYNTH[src][i % len(SYNTH[src])])
            i += 1
            payload_seq += 1
            last_payload = now
        if now - last_heartbeat >= a.heartbeat_s:
            emit(f"HEARTBEAT capture-alive capture_pid={os.getpid()} payload_seq={payload_seq}")
            last_heartbeat = now
        if now - last_push >= a.push_every_s or (off and os.path.getsize(path) - 0 > 65536 and now - last_push >= 1):
            push()
            last_push = now
        time.sleep(0.2)
    emit(f"STOP capture-exit capture_pid={os.getpid()} payload_seq={payload_seq}")
    push()


if __name__ == "__main__":
    main()
