#!/usr/bin/env bash
# checks/fixtures/proof_phase_doom.sh - make CHK-PHASE-DOOM refuse, one way at a time.
#
# A9 budgets three phases; a check that has only ever passed proves none of them. Each case under
# checks/fixtures/phase-doom/ is a lane directory whose phase record is wrong in exactly one way -
# a boot over its budget, a settle cut short, a phase with no recorded end, a record that goes
# backwards over a reboot, a boundary recorded twice, a phase name this check does not know - and
# this script asserts the exit code and the named FATAL, printing the check's own output.
#
#   usage: checks/fixtures/proof_phase_doom.sh
#   exit:  0 when every case behaved, 1 when one did not
set -uo pipefail

here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
check="$repo/checks/check_phase_doom.py"
cases="$here/phase-doom"

fails=0
total=0

run_case() { # dir want_rc want_code -- extra args
  local dir=$1 want_rc=$2 want_code=$3
  shift 3
  total=$((total + 1))
  echo "--- $(basename "$dir")${*:+ $*}"
  local out rc
  out=$(python3 "$check" "$dir" "$@" 2>&1)
  rc=$?
  printf '%s\n' "$out" | sed 's/^/    /'
  if [ "$rc" != "$want_rc" ]; then
    echo "    PROOF FAIL: exit $rc, wanted $want_rc"
    fails=$((fails + 1))
    return
  fi
  if [ "$want_code" != "-" ] && ! printf '%s' "$out" | grep -q "FATAL CHK-PHASE-DOOM $want_code"; then
    echo "    PROOF FAIL: no FATAL CHK-PHASE-DOOM $want_code in the output"
    fails=$((fails + 1))
    return
  fi
  if [ "$want_code" = "-" ]; then
    echo "    PROOF OK: exit $rc"
  else
    echo "    PROOF OK: exit $rc $want_code"
  fi
}

# The passing case first, so the refusals are refusals and not a blanket no.
run_case "$cases/pass-control"        0 -
run_case "$cases/boot-over"           1 PHASE-BOOT-OVER
run_case "$cases/settle-short"        1 PHASE-SETTLE-SHORT
run_case "$cases/settle-end-unknown"  1 PHASE-END-UNKNOWN
run_case "$cases/cap-over"            1 PHASE-CAP-OVER
# Moos's ruling, as a case: the cap is the boot+settle envelope, so a lane that settles inside
# 2700 s and then runs a 2600 s test stage is inside the rule. Counting pass-end here would fail
# every lane that settles and then tests, which is every lane.
run_case "$cases/cap-envelope"        0 -
run_case "$cases/order"               1 PHASE-ORDER
run_case "$cases/clock-reset"         1 PHASE-CLOCK-RESET
run_case "$cases/missing-file"        1 PHASE-EVIDENCE-MISSING
run_case "$cases/empty"               1 PHASE-EVIDENCE-EMPTY
run_case "$cases/unparseable"         1 PHASE-UNPARSEABLE
run_case "$cases/unknown-phase"       1 PHASE-UNKNOWN
run_case "$cases/duplicate"           1 PHASE-DUPLICATE
run_case "$cases/missing-phase"       1 PHASE-MISSING
run_case "$cases/anchor-conflict"     1 PHASE-ANCHOR-CONFLICT

# The TCG tier Moos ruled on 2026-12-22: "Settle 300 guest seconds on TCG, explicit fraction."
# A lane that declares the tier settles 300 s and states the fraction; a lane that declares
# nothing keeps the plan's 1800 s, so nothing is softened by silence.
run_case "$cases/tcg-300"            0 -
run_case "$cases/tcg-1800"           0 -
run_case "$cases/tcg-no-fraction"    1 SETTLE-FRACTION-MISSING
run_case "$cases/undeclared-300"     1 PHASE-SETTLE-SHORT
run_case "$cases/tcg-200"            1 PHASE-SETTLE-SHORT
run_case "$cases/tcg-budget-200"     1 SETTLE-TIER-BUDGET
run_case "$cases/tcg-fraction-wrong" 1 SETTLE-FRACTION-WRONG
run_case "$cases/tcg-on-kvm"         1 SETTLE-TIER-NOT-TCG
run_case "$cases/tier-unknown"       1 SETTLE-TIER-UNKNOWN
run_case "$cases/tier-unparseable"   1 SETTLE-TIER-UNPARSEABLE
run_case "$cases/tier-duplicate"     1 SETTLE-TIER-DUPLICATE
run_case "$cases/tier-empty"         1 SETTLE-TIER-EMPTY
run_case "$cases/tier-no-settle-s"   1 SETTLE-TIER-KEY
run_case "$cases/tier-stray-key"     1 SETTLE-TIER-KEY

# The failure text has to say which tier it judged and which number it used, so a reader never has
# to infer whether 300 or 1800 was in force.
total=$((total + 1))
echo "--- a declared TCG lane prints the tier and the number"
out=$(python3 "$check" "$cases/tcg-300" 2>&1)
if printf '%s' "$out" | grep -q 'tier tcg, 300/1800 of the plan' \
   && printf '%s' "$out" | grep -q 'settle: budget in force 300s'; then
  echo "    PROOF OK: tier tcg and 300s are both printed"
else
  echo "    PROOF FAIL: the passing TCG run does not print the tier and the budget it judged"
  fails=$((fails + 1))
fi

total=$((total + 1))
echo "--- an undeclared lane prints that no tier was declared and 1800"
out=$(python3 "$check" "$cases/undeclared-300" 2>&1)
if printf '%s' "$out" | grep -q 'budget in force is 1800s (no tier declared)' \
   && printf '%s' "$out" | grep -q 'tier:   none declared'; then
  echo "    PROOF OK: no tier and 1800s are both printed"
else
  echo "    PROOF FAIL: the undeclared refusal does not print the tier it judged and the number"
  fails=$((fails + 1))
fi

# The budgets are the plan's numbers, not constants baked into the check: state a tighter boot
# budget and the same passing lane fails on it.
run_case "$cases/pass-control"        1 PHASE-BOOT-OVER --boot-s 600
run_case "$cases/pass-control"        1 PHASE-SETTLE-SHORT --settle-s 2400
run_case "$cases/pass-control"        1 PHASE-CAP-OVER --cap-s 2400

# And the check itself, when it cannot run at all: exit 2, never a silent pass.
total=$((total + 1))
echo "--- no lane directory"
out=$(python3 "$check" "$cases/does-not-exist" 2>&1)
rc=$?
printf '%s\n' "$out" | sed 's/^/    /'
if [ "$rc" = 2 ] && printf '%s' "$out" | grep -q "FATAL CHK-PHASE-DOOM PHASE-ARGS"; then
  echo "    PROOF OK: exit 2 PHASE-ARGS"
else
  echo "    PROOF FAIL: exit $rc, wanted 2 PHASE-ARGS"
  fails=$((fails + 1))
fi

echo
echo "$((total - fails))/$total cases behaved"
[ "$fails" -eq 0 ]
