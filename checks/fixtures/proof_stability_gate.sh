#!/usr/bin/env bash
# checks/fixtures/proof_stability_gate.sh - make CHK-STABILITY-GATE fail, one condition at a time.
#
# A gate that has only ever passed is a gate nobody can trust, and the failure that matters most
# is the quiet one: a condition that reports success on evidence it never read. Each scenario
# below is the passing lane with exactly one thing changed - a pid that moves, a hole in the
# census, a focus streak too short, a launcher in focus, an ANR-shaped frame, no drawn page, a
# frame whose recorded hash is not its bytes, no boot_completed anchor - and this script asserts
# the exit code and the named FATAL, printing the check's own output.
#
#   usage: checks/fixtures/proof_stability_gate.sh
#   exit:  0 when every scenario behaved, 1 when one did not
set -uo pipefail

here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
check="$repo/checks/check_stability_gate.py"
maker="$here/stability-gate/make_lane.py"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

fails=0
total=0

run_case() { # scenario want_rc want_code
  local scenario=$1 want_rc=$2 want_code=$3 lane="$work/$1" out rc
  total=$((total + 1))
  echo "--- $scenario"
  if ! python3 "$maker" "$lane" "$scenario" >/dev/null; then
    echo "    PROOF FAIL: could not build the $scenario lane"
    fails=$((fails + 1))
    return
  fi
  out=$(python3 "$check" "$lane" 2>&1)
  rc=$?
  printf '%s\n' "$out" | grep -vE '^frame: |^NOTE ' | sed 's/^/    /'
  if [ "$rc" != "$want_rc" ]; then
    echo "    PROOF FAIL: exit $rc, wanted $want_rc"
    fails=$((fails + 1))
    return
  fi
  if [ "$want_code" != "-" ] && ! printf '%s' "$out" | grep -q "FATAL CHK-STABILITY-GATE $want_code"; then
    echo "    PROOF FAIL: no FATAL CHK-STABILITY-GATE $want_code in the output"
    fails=$((fails + 1))
    return
  fi
  if [ "$want_code" = "-" ]; then
    echo "    PROOF OK: exit $rc"
  else
    echo "    PROOF OK: exit $rc $want_code"
  fi
}

run_case pass           0 -
run_case pid-churn      1 PID-CHURN
run_case pid-absent     1 PID-NEVER-PRESENT
run_case census-gap     1 PID-CENSUS-GAP
run_case census-short   1 CENSUS-SHORT
run_case focus-short    1 FOCUS-STREAK-SHORT
run_case focus-fallback 1 FOCUS-NEVER-SETTINGS
run_case anr-frame      1 ANR-FRAME
run_case no-page        1 PIXELS-NO-SETTINGS-PAGE
run_case hash-mismatch  1 FRAME-HASH-MISMATCH
run_case no-anchor      1 ANCHOR-MISSING
run_case frames-empty   1 FRAMES-EMPTY

echo
echo "$((total - fails))/$total scenarios behaved"
[ "$fails" -eq 0 ]
