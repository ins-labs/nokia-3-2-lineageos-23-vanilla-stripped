#!/usr/bin/env bash
# checks/fixtures/proof_c11_party.sh - make CHK-C11-PARTY refuse, one way at a time.
#
# C11 is "Cross-party log agent always; same-party = preflight FAIL". The record this check reads is
# the probe's own (party-probe.txt) plus the agent's own line (party-agent.txt), both as a lane
# writes them: the lane at uid 1000, the dedicated log agent at uid 1001. One thing is broken in
# each case below.
#
#   usage: checks/fixtures/proof_c11_party.sh
#   exit:  0 when every case behaved, 1 when one did not
set -uo pipefail

here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
check="$repo/checks/check_c11_party.py"
cases="$here/c11-party"

fails=0
total=0

run_case() { # dir want_rc want_code
  local dir=$1 want_rc=$2 want_code=$3 out rc
  total=$((total + 1))
  echo "--- $(basename "$dir")"
  out=$(python3 "$check" "$dir" 2>&1)
  rc=$?
  printf '%s\n' "$out" | sed 's/^/    /'
  if [ "$rc" != "$want_rc" ]; then
    echo "    PROOF FAIL: exit $rc, wanted $want_rc"
    fails=$((fails + 1))
    return
  fi
  if [ "$want_code" != "-" ] && ! grep -q "FATAL CHK-C11-PARTY $want_code" <<<"$out"; then
    echo "    PROOF FAIL: no FATAL CHK-C11-PARTY $want_code in the output"
    fails=$((fails + 1))
    return
  fi
  echo "    PROOF OK: exit $rc ${want_code}"
}

run_case_a() { # dir want_rc want_code assignment want_note
  local dir=$1 want_rc=$2 want_code=$3 asg=$4 want_note=$5 out rc
  total=$((total + 1))
  echo "--- $(basename "$dir") (with $(basename "$asg"))"
  out=$(python3 "$check" "$dir" --assignment "$asg" 2>&1)
  rc=$?
  printf '%s\n' "$out" | sed 's/^/    /'
  if [ "$rc" != "$want_rc" ]; then
    echo "    PROOF FAIL: exit $rc, wanted $want_rc"; fails=$((fails + 1)); return
  fi
  if [ -n "$want_code" ] && ! grep -q "CHK-C11-PARTY $want_code" <<<"$out"; then
    echo "    PROOF FAIL: no CHK-C11-PARTY $want_code in the output"; fails=$((fails + 1)); return
  fi
  if [ -n "$want_note" ] && ! grep -q "$want_note" <<<"$out"; then
    echo "    PROOF FAIL: the output does not say \"$want_note\""; fails=$((fails + 1)); return
  fi
  echo "    PROOF OK: exit $rc ${want_code}${want_note:+ / $want_note}"
}

run_case "$cases/ok"             0 -
run_case "$cases/missing"        2 PARTY-NOT-RECORDED
run_case "$cases/not-created"    1 PARTY-USER-NOT-CREATED
run_case "$cases/same-uid"       1 PARTY-SAME-UID
# One uid is one party. The experiment's same-party arm runs exactly that condition, so the check
# has to tell "declared by design" from "the separation failed", and only the assignment record
# can. Without one, nothing changes: same uid is a FATAL.
run_case_a "$cases/same-uid-by-design" 0 PARTY-SAME-BY-DESIGN \
    "$cases/same-uid-by-design/assignment.json" "does NOT prove separation"
run_case_a "$cases/same-uid-undeclared" 1 PARTY-SAME-UID \
    "$cases/same-uid-undeclared/assignment.json" "no assignment record declares same_party_by_design"
run_case "$cases/root-probe"     1 PARTY-ROOT-PROBE
run_case "$cases/unbound"        1 PARTY-IDENTITY-UNBOUND
run_case "$cases/no-agent-line"  1 PARTY-IDENTITY-UNBOUND
run_case "$cases/mode-writable"  1 PARTY-MODE-WRONG
run_case "$cases/cross-allowed"  1 PARTY-CROSS-WRITE-ALLOWED
run_case "$cases/reply-denied"   1 PARTY-REPLY-WRITE-DENIED
run_case "$cases/not-in-log"     1 PARTY-NOT-IN-LANE-LOG

echo
if [ "$fails" -eq 0 ]; then
  echo "proof: $total/$total cases behaved"
  exit 0
fi
echo "proof: $fails of $total cases misbehaved"
exit 1
