#!/usr/bin/env python3
"""Tests for the two harness faults that stopped probe lane 50722610823 on 2026-12-21.

1. The stream-gate watcher stopped a healthy attempt because the guest's logcat writer
   announced an exit and came straight back: hvc-console.log carried `stream ended` at line
   1522 and `stream start` at line 1523, and the watcher treated any end marker after the
   baseline as a dead stream. The guest was alive the whole time and the kernel serial kept
   growing. A stream that ends and stays ended must still stop the attempt; a writer that
   restarts within the grace window must not.

2. live-session.sh called live_publish without sourcing the file that defines it, so every
   iteration printed `live_publish: command not found` and the `|| true` hid a dead publish
   loop.

Run: python3 tests/gate-live/test_gate_live.py
No network, no device, no Docker. Exit 0 when every test passes.
"""
import os
import pathlib
import signal
import subprocess
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[2]
GATE = ROOT / "scripts" / "stream-gate.sh"
LIVE = ROOT / "scripts" / "live-session.sh"
START = "HARNESS-LIVE-LOGCAT ---- stream start uptime=415 boot_completed=1 mode=full ----"
END = "HARNESS-LIVE-LOGCAT ---- stream ended uptime=412, restarting ----"

results = []


def record(name, ok, detail):
    results.append((name, ok, detail))
    print(f"{'PASS' if ok else 'FAIL'} {name}: {detail}")


def make_out():
    out = pathlib.Path(tempfile.mkdtemp(prefix="gate-"))
    (out / "serial.log").write_text("[    0.000000][    T1] Booting Linux\n")
    (out / "hvc-console.log").write_text("")
    (out / "qemu-host.log").write_text("qemu\n")
    (out / "qemu.pid").write_text(str(os.getpid()))
    return out


def grow(out, seconds, interval=0.2):
    """Keep the guest kernel serial moving, which is the guest's own heartbeat."""
    end = time.time() + seconds
    n = 0
    while time.time() < end:
        with (out / "serial.log").open("a") as fh:
            fh.write(f"[ {n}.000000][  T270] logd: Skipping entries from slow reader\n")
        n += 1
        time.sleep(interval)


def start_watcher(out, grace, tick):
    fake_pass = subprocess.Popen(["sleep", "600"])
    env = dict(os.environ, GATE_RESUME_GRACE=str(grace), GATE_TICK=str(tick))
    watcher = subprocess.Popen(
        ["bash", str(GATE), "watch", str(out), str(fake_pass.pid)],
        env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return fake_pass, watcher


def stop(p, watcher):
    # Reap the fake pass before waiting on the watcher: an unreaped child is a zombie, and
    # `kill -0` on a zombie succeeds, so the watcher would never see it as gone.
    try:
        p.send_signal(signal.SIGTERM)
    except OSError:
        pass
    try:
        p.wait(timeout=5)
    except subprocess.TimeoutExpired:
        p.kill()
        p.wait(timeout=5)
    try:
        watcher.wait(timeout=15)
    except subprocess.TimeoutExpired:
        watcher.kill()
        watcher.wait(timeout=5)
    return watcher.returncode


def test_restart_does_not_stop():
    out = make_out()
    fake_pass, watcher = start_watcher(out, grace=2, tick=0.5)
    time.sleep(0.6)
    with (out / "hvc-console.log").open("a") as fh:
        fh.write(START + "\n")
    time.sleep(0.6)
    with (out / "hvc-console.log").open("a") as fh:
        fh.write(END + "\n")
    time.sleep(0.3)
    with (out / "hvc-console.log").open("a") as fh:
        fh.write(START + "\n")
    # Keep the pass alive past the old watcher's fixed 10s tick, so the restart is judged on the
    # markers rather than on the pass having already gone away.
    grow(out, 12.0)
    rc = stop(fake_pass, watcher)
    log = (out / "stream-gate.log").read_text()
    ok = "HARDSTOP" not in log and rc == 0
    record("restart-within-grace-is-not-a-dead-stream", ok,
           f"watcher_exit={rc} hardstop={'HARDSTOP' in log}")


def test_end_without_restart_stops():
    out = make_out()
    fake_pass, watcher = start_watcher(out, grace=1, tick=0.5)
    time.sleep(0.6)
    with (out / "hvc-console.log").open("a") as fh:
        fh.write(START + "\n")
    time.sleep(0.6)
    with (out / "hvc-console.log").open("a") as fh:
        fh.write(END + "\n")
    grow(out, 4.0)
    try:
        fake_pass.wait(timeout=10)
        killed = fake_pass.returncode != 0
    except subprocess.TimeoutExpired:
        killed = False
        fake_pass.kill()
    try:
        watcher.wait(timeout=10)
        rc = watcher.returncode
    except subprocess.TimeoutExpired:
        watcher.kill()
        rc = 99
    log = (out / "stream-gate.log").read_text()
    ok = "HARDSTOP" in log and rc == 1 and killed
    record("end-with-no-restart-still-stops-the-attempt", ok,
           f"watcher_exit={rc} hardstop={'HARDSTOP' in log} pass_killed={killed}")


def test_no_end_no_stop():
    out = make_out()
    fake_pass, watcher = start_watcher(out, grace=1, tick=0.5)
    time.sleep(0.6)
    with (out / "hvc-console.log").open("a") as fh:
        fh.write(START + "\n")
    grow(out, 2.0)
    rc = stop(fake_pass, watcher)
    log = (out / "stream-gate.log").read_text()
    ok = "HARDSTOP" not in log and rc == 0
    record("open-stream-is-never-stopped", ok,
           f"watcher_exit={rc} hardstop={'HARDSTOP' in log}")


def test_live_session_defines_live_publish():
    out = make_out()
    (out / "live-state").mkdir()
    env = dict(os.environ, LIVE_SESSION_INTERVAL="1")
    env.pop("GITHUB_RUN_ID", None)
    deadline = int(time.time()) + 2
    p = subprocess.run(["bash", str(LIVE), str(out), str(deadline)],
                       env=env, capture_output=True, timeout=60)
    err = p.stderr.decode("utf-8", "replace")
    ok = "command not found" not in err and p.returncode == 0
    record("live-session-has-live-publish", ok,
           f"exit={p.returncode} stderr_missing_function={'command not found' in err}")


def test_closed_then_restart_later_does_not_stop():
    """The shape that killed run 50732050975: the writer's end is seen at one tick and the
    restart arrives after it. The first sight of a closed stream must decide nothing."""
    out = make_out()
    fake_pass, watcher = start_watcher(out, grace=6, tick=0.5)
    time.sleep(0.6)
    with (out / "hvc-console.log").open("a") as fh:
        fh.write(START + "\n")
    time.sleep(0.6)
    with (out / "hvc-console.log").open("a") as fh:
        fh.write(END + "\n")
    # Let at least one tick observe the closed stream before the writer comes back.
    grow(out, 3.0)
    with (out / "hvc-console.log").open("a") as fh:
        fh.write(START + "\n")
    grow(out, 4.0)
    rc = stop(fake_pass, watcher)
    log = (out / "stream-gate.log").read_text()
    ok = "HARDSTOP" not in log and rc == 0
    record("closed-then-restarted-later-is-not-a-dead-stream", ok,
           f"watcher_exit={rc} hardstop={'HARDSTOP' in log}")


def test_frozen_serial_is_named_as_guest_gone():
    """A closed stream and a guest that stopped logging is a dead attempt, and the line says
    which of the two it saw."""
    out = make_out()
    fake_pass, watcher = start_watcher(out, grace=2, tick=0.5)
    time.sleep(0.6)
    with (out / "hvc-console.log").open("a") as fh:
        fh.write(START + "\n")
    time.sleep(0.6)
    with (out / "hvc-console.log").open("a") as fh:
        fh.write(END + "\n")
    # No further serial growth: the guest itself has stopped.
    deadline = time.time() + 10
    while time.time() < deadline and watcher.poll() is None:
        time.sleep(0.2)
    log = (out / "stream-gate.log").read_text()
    rc = watcher.poll()
    ok = "HARDSTOP" in log and "did not grow" in log and rc == 1
    record("closed-stream-with-frozen-serial-stops-and-says-so", ok,
           f"watcher_exit={rc} named={'did not grow' in log}")
    for proc in (fake_pass, watcher):
        try:
            proc.kill()
        except OSError:
            pass


def main():
    test_restart_does_not_stop()
    test_end_without_restart_stops()
    test_no_end_no_stop()
    test_closed_then_restart_later_does_not_stop()
    test_frozen_serial_is_named_as_guest_gone()
    test_live_session_defines_live_publish()
    bad = [n for n, ok, _ in results if not ok]
    print(f"\n{len(results) - len(bad)}/{len(results)} passed")
    if bad:
        print("failed: " + ", ".join(bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
