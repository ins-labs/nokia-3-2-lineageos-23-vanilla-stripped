#!/usr/bin/env bash
# checks/fixtures/proof_alert_latency.sh - make CHK-ALERT-LATENCY refuse, one way at a time.
#
# B14 with Moos's bound (instant = 60 s host). Each case is a lane directory holding the two
# records the lane writes - alert-events.jsonl from the host-side reader and alert-reactions.jsonl
# from the agent - joined on event_id. The passing case has all six sources answered inside the
# bound; every other case breaks exactly one thing.
#
#   usage: checks/fixtures/proof_alert_latency.sh
#   exit:  0 when every case behaved, 1 when one did not
set -uo pipefail

here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
check="$repo/checks/check_alert_latency.py"
cases="$here/alert-latency"

fails=0
total=0

run_case() { # dir want_rc want_code want_text
  local dir=$1 want_rc=$2 want_code=$3 want_text=${4:-} out rc
  total=$((total + 1))
  echo "--- $(basename "$dir")"
  out=$(python3 "$check" "$dir" 2>&1)
  rc=$?
  printf '%s\n' "$out" | sed 's/^/    /'
  if [ "$rc" != "$want_rc" ]; then echo "    PROOF FAIL: exit $rc, wanted $want_rc"; fails=$((fails + 1)); return; fi
  if [ "$want_code" != "-" ] && ! grep -q "FATAL CHK-ALERT-LATENCY $want_code" <<<"$out"; then
    echo "    PROOF FAIL: no FATAL CHK-ALERT-LATENCY $want_code in the output"; fails=$((fails + 1)); return
  fi
  if [ -n "$want_text" ] && ! grep -qF "$want_text" <<<"$out"; then
    echo "    PROOF FAIL: the refusal does not name '$want_text'"; fails=$((fails + 1)); return
  fi
  echo "    PROOF OK: exit $rc ${want_code}"
}

run_case "$cases/clean"          0 -
run_case "$cases/late"           1 ALERT-LATE "51068963007-000003 (oom): reacted 75.0s after the event, bound 60s"
run_case "$cases/unanswered"     1 ALERT-UNANSWERED "51068963007-000006 (tombstone"
run_case "$cases/missing-source" 1 ALERT-SOURCES-MISSING "no event for oom"
run_case "$cases/unknown-source" 1 ALERT-SOURCE-UNKNOWN "names source 'selinux'"
run_case "$cases/not-recorded"   2 ALERT-NOT-RECORDED

echo
if [ "$fails" -eq 0 ]; then echo "proof: $total/$total cases behaved"; exit 0; fi
echo "proof: $fails of $total cases misbehaved"
exit 1
