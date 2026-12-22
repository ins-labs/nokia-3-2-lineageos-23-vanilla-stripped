#!/usr/bin/env python3
"""B14's two halves, run on this host: the emitter and the check, end to end.

The check is proved by its own proof script; this proves the writer, because a check that joins
records nobody writes would pass on a lane that produced nothing. scripts/loki-logcat.py is run
here against a console file carrying one line of each of the six kinds, and the test asserts:

  - all six sources appear in alert-events.jsonl, each with a numeric host_mono and a unique id;
  - the guest logcat stamp is carried as context and is not what the check subtracts;
  - with no reactions the check refuses ALERT-UNANSWERED (the join is live, not decorative);
  - with a reaction per event written by scripts/alert-react.py, the check passes.

usage: python3 tests/alert-latency/test_emitter.py
exit 0 when every case passes, 1 when one does not.
"""
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[2]
SHIPPER = ROOT / "scripts" / "loki-logcat.py"
REACT = ROOT / "scripts" / "alert-react.py"
CHECK = ROOT / "checks" / "check_alert_latency.py"

CONSOLE = """[    0.000000] Booting Linux on physical CPU 0x0000000000
HARNESS-LIVE-LOGCAT 12-22 09:00:01.000  1000  1001 E am_anr: [0,1000,com.android.settings,0]
HARNESS-LIVE-LOGCAT 12-22 09:00:02.000  1000  1001 E Watchdog: WATCHDOG KILLING SYSTEM PROCESS: Blocked in monitor
HARNESS-LIVE-LOGCAT 12-22 09:00:03.000  1000  1001 I am_kill: [0,1002,com.android.chrome,100,oom]
HARNESS-LIVE-LOGCAT 12-22 09:00:04.000  1000  1001 I am_proc_start: [0,1003,1004,zygote64,started]
HARNESS-LIVE-LOGCAT 12-22 09:00:05.000  1000  1001 I am_proc_start: [0,1005,1006,zygote64,started]
HARNESS-LIVE-LOGCAT 12-22 09:00:06.000  1000  1001 I TOMBSTONE-LOOK: looked_at=/data/tombstones found=1
[    0.000000] Booting Linux on physical CPU 0x0000000000
"""


def run_shipper(lane):
    (lane / "hvc-console.log").write_text(CONSOLE)
    env = dict(os.environ)
    for key in ("LOKI_URL", "LOKI_USER", "LOKI_TOKEN"):
        env.pop(key, None)
    proc = subprocess.Popen([sys.executable, str(SHIPPER), str(lane), "test-run", "control"],
                            env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    deadline = time.time() + 30
    while time.time() < deadline:
        path = lane / "alert-events.jsonl"
        if path.exists() and len(path.read_text().splitlines()) >= 6:
            break
        time.sleep(0.2)
    (lane / "live-state" / "stop-guest-logcat").touch()
    try:
        proc.wait(timeout=20)
    except subprocess.TimeoutExpired:
        proc.kill()
    path = lane / "alert-events.jsonl"
    return [json.loads(l) for l in path.read_text().splitlines() if l.strip()] if path.exists() else []


def check(lane):
    return subprocess.run([sys.executable, str(CHECK), str(lane)], capture_output=True, text=True)


def main():
    failures = 0
    lane = pathlib.Path(tempfile.mkdtemp())
    (lane / "live-state").mkdir()
    events = run_shipper(lane)
    sources = {e.get("source") for e in events}
    want = {"anr", "panic", "oom", "reset", "pid-churn", "tombstone"}
    try:
        assert want <= sources, f"emitter produced {sorted(sources)}, wanted {sorted(want)}"
        ids = [e["event_id"] for e in events]
        assert len(ids) == len(set(ids)), f"event ids are not unique: {ids}"
        assert all(isinstance(e["host_mono"], (int, float)) for e in events), "host_mono is not numeric"
        assert all(e.get("guest_logcat_time") is not None for e in events), "the guest stamp is not carried"
        print(f"  emitter: ok ({len(events)} events, six sources, unique ids, host_mono numeric)")
    except AssertionError as exc:
        failures += 1
        print(f"  emitter: FAIL {exc}")
        print(f"{3 - failures}/3 cases pass")
        return 1

    refused = check(lane)
    try:
        assert refused.returncode == 1 and "ALERT-UNANSWERED" in refused.stdout, refused.stdout
        print("  unanswered: ok (the check refuses events with no reaction)")
    except AssertionError as exc:
        failures += 1
        print(f"  unanswered: FAIL {exc}")

    for event in events:
        subprocess.run([sys.executable, str(REACT), str(lane), event["event_id"]], check=True,
                       capture_output=True, text=True)
    passed = check(lane)
    try:
        assert passed.returncode == 0, passed.stdout
        print(f"  answered: ok ({passed.stdout.strip()})")
    except AssertionError as exc:
        failures += 1
        print(f"  answered: FAIL {exc}")

    print(f"{3 - failures}/3 cases pass")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
