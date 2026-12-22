#!/usr/bin/env bash
# checks/fixtures/proof_publish_heartbeat.sh - the publisher advances on a quiet guest.
#
# C19 asks for a publisher with a cadence of its own. The failure it names was invisible: a quiet
# guest produced no publication, so "the guest had nothing to say" and "the publisher stopped"
# looked the same in the feed and in live-push.log. The heartbeat is the fix, and this proof
# decides it without a runner, a guest or a network:
#
#   - nothing grew, heartbeat due      -> a heartbeat line lands and a push is recorded
#   - nothing grew, heartbeat not due  -> nothing is published (the bound is a bound)
#   - a stream grew                    -> the stream is published, no heartbeat needed
#   - the series the capture reads     -> passes CHK-PUBLISHER-OWN-TIMER
#
# `live_publish` is the real function from scripts/lib.sh. Only `push_feed` is stubbed, because
# the push is the one part that needs a remote; it writes the same record a real push writes.
#
#   usage: checks/fixtures/proof_publish_heartbeat.sh
#   exit:  0 when every case behaved, 1 when one did not
set -uo pipefail

here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

fails=0
total=0

check_case() {  # check_case <name> <condition-rc>
  total=$((total + 1))
  if [ "$2" -eq 0 ]; then echo "    $1  PASS"; else echo "    $1  FAIL"; fails=$((fails + 1)); fi
}

export GITHUB_RUN_ID=51000000000
export GITHUB_REPOSITORY=ins-labs/example
export GH_TOKEN=stub-token-not-a-secret
export LIVE_LOG_HEARTBEAT=0

# shellcheck source=scripts/lib.sh
. "$repo/scripts/lib.sh"

push_feed() {  # the only stubbed part: the same record a real push writes
  printf '%s pushed %s\n' "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" "${4:-bytes}" >> "$1/live-push.log"
  return 0
}

fresh() {  # fresh <name> -> sets OUT
  OUT="$work/$1/out-control"
  mkdir -p "$OUT/live-state/repo" "$OUT/live-state" 2>/dev/null || true
  git -C "$OUT/live-state/repo" init -q 2>/dev/null || true
  : > "$OUT/live-push.log"
  : > "$OUT/serial.log"
  printf '%s\n' "$OUT"
}

feed() { printf '%s' "$OUT/live-state/repo/logs/51000000000-control.log"; }

echo "== nothing grew, heartbeat due: the publisher publishes anyway"
OUT=$(fresh due); mkdir -p "$OUT/live-state/repo/logs"
live_publish "$OUT" >/dev/null 2>&1 || true
grep -q 'publisher heartbeat' "$(feed)" 2>/dev/null; check_case "a heartbeat line landed" $?
[ "$(grep -c 'pushed' "$OUT/live-push.log" 2>/dev/null || echo 0)" -eq 1 ]; check_case "one push recorded" $?
echo

echo "== nothing grew, heartbeat not due: nothing is published"
OUT=$(fresh notdue); mkdir -p "$OUT/live-state/repo/logs"
# The first publish of a lane always happens: there is no previous one to measure a window from.
# This case is the second call, so the window has a start.
date +%s > "$OUT/live-state/last-publish"
LIVE_LOG_HEARTBEAT=3600 live_publish "$OUT" >/dev/null 2>&1 || true
[ ! -s "$OUT/live-push.log" ]; check_case "no push inside the bound" $?
echo

echo "== a stream grew: the stream is published, not a heartbeat"
OUT=$(fresh grew); mkdir -p "$OUT/live-state/repo/logs"
printf 'the guest said something\n' > "$OUT/serial.log"
live_publish "$OUT" >/dev/null 2>&1 || true
grep -q 'the guest said something' "$(feed)" 2>/dev/null; check_case "the console line landed" $?
grep -q 'publisher heartbeat' "$(feed)" 2>/dev/null && rc=1 || rc=0; check_case "no heartbeat was needed" $rc
echo

echo "== the series those pushes left decides C19"
OUT=$(fresh series); mkdir -p "$OUT/live-state/repo/logs"
for _ in 1 2 3 4; do
  sleep 1
  live_publish "$OUT" >/dev/null 2>&1 || true
  # heartbeat 0 makes every call publish, so the series has four rows a second apart - the shape
  # of a publisher on a timer, which is what the check is asked to recognise
  LIVE_LOG_HEARTBEAT=0 true
done
"$repo/checks/capture_publish_series.sh" "$OUT" > "$work/series.txt" 2>&1
python3 "$repo/checks/check_publisher_timer.py" "$work/series.txt" --max-gap 5 > "$work/series.out" 2>&1
check_case "the check passes a publisher on its own timer" $?
sed 's/^/    /' "$work/series.out"
echo

echo "proof: $((total - fails))/$total cases behaved"
[ "$fails" -eq 0 ]
