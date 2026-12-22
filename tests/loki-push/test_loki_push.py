#!/usr/bin/env python3
"""The Loki shipper's push record, run on a fake endpoint: retry, count, and halt at three.

B15 is "Loki push every line, scoped token vault-only; push failure 3x = halt". CHK-LOKI-PUSH
decides the record a lane writes; this test proves the writer that produces it, by running
`scripts/loki-logcat.py` itself against a stubbed opener, so no network and no Grafana account is
involved. The stub answers with a scripted sequence of ok / http / unreachable.

Cases:
  clean       good pushes                -> every captured line sent, counter 0, no halt
  recovers    fail, fail, ok             -> counter back to 0, no halt, nothing lost
  halts       unreachable, ...           -> halt marker after the third, and the record says so

usage: python3 tests/loki-push/test_loki_push.py
exit 0 when every case passes, 1 when one does not.
"""
import os
import pathlib
import subprocess
import sys
import tempfile
import textwrap
import threading
import time

ROOT = pathlib.Path(__file__).resolve().parents[2]
SHIPPER = ROOT / "scripts" / "loki-logcat.py"

DRIVER = textwrap.dedent("""
    import runpy, sys, urllib.error as e, urllib.request as u
    plan = [p for p in sys.argv[1].split(",") if p]
    lane = sys.argv[2]
    state = {"i": 0}
    class Resp:
        status = 204
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self, *a): return b""
    class Opener:
        def open(self, req, timeout=None):
            kind = plan[min(state["i"], len(plan) - 1)]; state["i"] += 1
            if kind == "ok": return Resp()
            if kind == "http": raise e.HTTPError(req.full_url, 500, "boom", {}, None)
            raise e.URLError("down")
    u.build_opener = lambda *a, **k: Opener()
    sys.argv = ["loki-logcat.py", lane, "test-run", "control"]
    runpy.run_path(SHIPPER, run_name="__main__")
""").replace("SHIPPER", repr(str(SHIPPER)))


def stop_when(lane, attempts, cap=30):
    """Touch the shipper's own stop file (live-state/stop-guest-logcat) once it has
    recorded `attempts` pushes.

    The shipper ends on that file, the way the lane ends it at the end of a pass; without it the
    loop would keep waiting for lines that are already all read.
    """
    def watch():
        deadline = time.time() + cap
        record = lane / "loki-push.log"
        while time.time() < deadline:
            if record.exists() and len(record.read_text().splitlines()) >= attempts:
                break
            time.sleep(0.1)
        (lane / "live-state" / "stop-guest-logcat").touch()
    thread = threading.Thread(target=watch, daemon=True)
    thread.start()
    return thread


def run(plan, lines, attempts, timeout=90):
    lane = pathlib.Path(tempfile.mkdtemp())
    (lane / "live-state").mkdir()
    # With GUEST_LOGCAT_LOKI=on the lane keeps the console log in its private directory, which is
    # the path the shipper reads: the same rule it follows at run time.
    (lane / "guest-logcat-private").mkdir()
    (lane / "guest-logcat-private" / "hvc-console.log").write_text("".join(
        "HARNESS-LIVE-LOGCAT 12-22 08:00:0%d.000  1000  1001 I Tag: line %d\n" % (i % 10, i)
        for i in range(lines)))
    stop_when(lane, attempts)
    env = dict(os.environ)
    env.update({"LOKI_URL": "https://logs-prod-012.grafana.net/loki/api/v1/push",
                "LOKI_USER": "1833339", "LOKI_TOKEN": "test-token-not-a-secret",
                "GUEST_LOGCAT_LOKI": "on"})
    proc = subprocess.run([sys.executable, "-c", DRIVER, plan, str(lane)],
                          capture_output=True, text=True, timeout=timeout, env=env)
    if proc.returncode != 0:
        raise AssertionError(f"shipper failed rc={proc.returncode}: {proc.stderr[-600:]}")
    path = lane / "loki-push.log"
    rows = []
    for line in (path.read_text().splitlines() if path.exists() else []):
        fields = dict(t.split("=", 1) for t in line.split()[1:] if "=" in t)
        rows.append(fields)
    status = lane / "guest-logcat-status.txt"
    return lane, rows, status.read_text() if status.exists() else ""


def case_clean():
    lane, rows, status = run("ok", 600, 3)
    ok = [r for r in rows if r.get("result") == "ok"]
    assert ok, f"no successful push recorded: {rows}"
    assert all(r["consecutive_failures"] == "0" for r in ok), rows
    assert not (lane / "live-state" / "loki-halt").exists(), "a clean lane halted"
    assert "LOKI-PUSH-HALT" not in status, status
    assert int(ok[-1]["sent"]) == int(ok[-1]["captured"]), (ok[-1], status)


def case_recovers():
    lane, rows, status = run("http,http,ok", 600, 3)
    assert [r.get("result") for r in rows][:2] == ["fail", "fail"], rows
    last_ok = [r for r in rows if r.get("result") == "ok"]
    assert last_ok and last_ok[-1]["consecutive_failures"] == "0", rows
    assert not (lane / "live-state" / "loki-halt").exists(), "two failures must not halt"
    assert int(last_ok[-1]["sent"]) == int(last_ok[-1]["captured"]), (last_ok[-1], status)


def case_halts():
    lane, rows, status = run("unreachable", 600, 4)
    fails = [r for r in rows if r.get("result") == "fail"]
    assert len(fails) == 3, f"wanted three attempts before the halt, got {len(fails)}: {rows}"
    assert [r["consecutive_failures"] for r in fails] == ["1", "2", "3"], rows
    marker = lane / "live-state" / "loki-halt"
    assert marker.exists(), "three consecutive failures did not halt"
    assert "consecutive failures" in marker.read_text(), marker.read_text()
    assert any(r.get("result") == "halt" for r in rows), rows
    assert "LOKI-PUSH-HALT" in status, status


def main():
    failures = 0
    for name, fn in (("clean", case_clean), ("recovers", case_recovers), ("halts", case_halts)):
        try:
            fn()
            print(f"  {name}: ok")
        except AssertionError as exc:
            failures += 1
            print(f"  {name}: FAIL {exc}")
    print(f"{3 - failures}/3 cases pass")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
