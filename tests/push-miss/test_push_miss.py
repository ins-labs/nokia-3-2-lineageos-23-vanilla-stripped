#!/usr/bin/env python3
"""C4's push accounting, run against a stubbed push: the counting, not the check's opinion of it.

C4 is "Single missed push = INFRA_FAIL, halt only second consecutive". CHK-PUSH-MISS decides the
record; this test drives the writer, `push_feed` in scripts/push-feed.sh, with a `git` on PATH that
fails and succeeds on a scripted plan, so the pass's own code is what is measured.

Cases:
  one-miss     fail, ok          -> INFRA_FAIL action=continue, no halt, the counter back to 0
  two-misses   fail, fail        -> HALT action=halt, the marker written, counter 2
  resets       fail, ok, fail    -> the second miss is miss=1 again, and still no halt

usage: python3 tests/push-miss/test_push_miss.py
exit 0 when every case passes, 1 when one does not.
"""
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
FEED = ROOT / "scripts" / "push-feed.sh"

DRIVER = """
set -u
. "$FEED"
while read -r _step; do
  push_feed "$OUT" "$OUT" main "console=1 logcat=2 host=3 bytes"
done < "$PLAN"
"""
FAKE_GIT = """#!/bin/sh
n=$(cat "$PLAN_COUNTER" 2>/dev/null || echo 0)
n=$((n + 1))
echo "$n" > "$PLAN_COUNTER"
line=$(sed -n "${n}p" "$PLAN")
[ "$line" = "ok" ]
"""


def run(plan):
    lane = pathlib.Path(tempfile.mkdtemp())
    bin_dir = lane / "bin"
    bin_dir.mkdir()
    git = bin_dir / "git"
    git.write_text(FAKE_GIT)
    git.chmod(0o755)
    (lane / "plan.txt").write_text("\n".join(plan) + "\n")
    env = dict(os.environ)
    env.update({"PATH": f"{bin_dir}:/usr/bin:/bin", "PLAN": str(lane / "plan.txt"),
                "PLAN_COUNTER": str(lane / "counter.txt"), "GITHUB_RUN_ID": "test-run",
                "OUT": str(lane), "FEED": str(FEED)})
    proc = subprocess.run(["bash", "-c", DRIVER], capture_output=True, text=True, env=env, timeout=120)
    if proc.returncode != 0:
        raise AssertionError(f"push_feed failed: {proc.stderr[-500:]}")
    log = (lane / "live-push.log").read_text() if (lane / "live-push.log").exists() else ""
    marker = (lane / "live-state" / "push-halt").read_text() if (lane / "live-state" / "push-halt").exists() else ""
    misses = (lane / "live-state" / "push-misses").read_text().strip() if (lane / "live-state" / "push-misses").exists() else ""
    return log, marker, misses


def case_one_miss():
    log, marker, misses = run(["fail", "ok"])
    assert "HARNESS-LIVELOG-FAILED" in log, log
    assert "action=continue" in log and "consecutive=1" in log, log
    assert "HARNESS-PUSH-HALT" not in log, log
    assert not marker, marker
    assert misses == "0", misses
    assert " pushed " in log, log


def case_two_misses():
    log, marker, misses = run(["fail", "fail"])
    assert "action=halt" in log and "consecutive=2" in log, log
    assert marker, "no push-halt marker after two consecutive misses"
    assert "misses=2" in marker, marker
    assert misses == "2", misses


def case_resets():
    log, marker, misses = run(["fail", "ok", "fail"])
    infra = [l for l in log.splitlines() if "HARNESS-PUSH-INFRA-FAIL" in l]
    assert len(infra) == 2, log
    assert all("consecutive=1" in l for l in infra), infra
    assert not marker, "a success between misses must reset the count"
    assert misses == "1", misses


def main():
    failures = 0
    for name, fn in (("one-miss", case_one_miss), ("two-misses", case_two_misses), ("resets", case_resets)):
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
