#!/usr/bin/env bash
# checks/fixtures/proof_stream_gate.sh - make CHK-STREAM-GATE refuse, one way at a time.
#
# C7 says the no-log gate refuses when a source is dead or missing and the command is not executed;
# B11 says a byte-counter watchdog advances, and that heartbeat-only advancement is a FAIL. Each
# case below is a lane directory holding the gate's own two records and the pass's milestone clock,
# with one thing broken, and this script asserts the exit code and the named FATAL, printing the
# check's own output. The passing case comes first.
#
#   usage: checks/fixtures/proof_stream_gate.sh
#   exit:  0 when every case behaved, 1 when one did not
set -uo pipefail

here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
check="$repo/checks/check_stream_gate.py"
make="$here/stream-gate/make_lane.py"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

fails=0
total=0

run_case() { # case want_rc want_code
  local case_name=$1 want_rc=$2 want_code=$3 dir out rc
  total=$((total + 1))
  dir="$work/$case_name"
  python3 "$make" "$dir" "$case_name" >/dev/null || { echo "--- $case_name: make_lane failed"; fails=$((fails + 1)); return; }
  echo "--- $case_name"
  out=$(python3 "$check" "$dir" 2>&1)
  rc=$?
  printf '%s\n' "$out" | sed 's/^/    /'
  if [ "$rc" != "$want_rc" ]; then
    echo "    PROOF FAIL: exit $rc, wanted $want_rc"
    fails=$((fails + 1))
    return
  fi
  if [ "$want_code" != "-" ] && ! grep -q "FATAL CHK-STREAM-GATE $want_code" <<<"$out"; then
    echo "    PROOF FAIL: no FATAL CHK-STREAM-GATE $want_code in the output"
    fails=$((fails + 1))
    return
  fi
  echo "    PROOF OK: exit $rc ${want_code}"
}

run_case pass-control        0 -
run_case pass-refused        0 -
run_case no-host-line        1 GATE-NOT-RUN
run_case no-guest-line       1 GATE-NOT-RUN
run_case refusal-unexplained 1 GATE-REFUSAL-UNEXPLAINED
run_case state-conflict      1 GATE-STATE-CONFLICT
run_case state-missing       1 GATE-STATE-MISSING
run_case ran-after-refusal   1 GATE-RAN-AFTER-REFUSAL
run_case no-counter          1 STALLED-NO-COUNTER
run_case stalled             1 STALLED-PIPE
run_case counter-conflict    1 STALLED-COUNTER-CONFLICT
run_case clock-backwards     1 STALLED-CLOCK-BACKWARDS
run_case unparseable-line    1 GATE-LINE-UNPARSEABLE
run_case missing-record      2 GATE-EVIDENCE-MISSING

echo
echo "$((total - fails))/$total cases behaved"
[ "$fails" -eq 0 ]
