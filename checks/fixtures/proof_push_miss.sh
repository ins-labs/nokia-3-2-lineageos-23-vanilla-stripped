#!/usr/bin/env bash
# checks/fixtures/proof_push_miss.sh - make CHK-PUSH-MISS refuse, one way at a time.
#
# C4 is "Single missed push = INFRA_FAIL, halt only second consecutive". Each case below is a lane
# directory holding live-push.log as the publisher writes it, and where the case is a halt, the
# marker it leaves. The two that matter most are here as lanes that could really have run: one
# miss that the pass survived, and a stop after two. This asserts the exit code and the named
# FATAL and prints the check's own output.
#
#   usage: checks/fixtures/proof_push_miss.sh
#   exit:  0 when every case behaved, 1 when one did not
set -uo pipefail

here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
check="$repo/checks/check_push_miss.py"
cases="$here/push-miss"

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
  if [ "$want_code" != "-" ] && ! grep -q "FATAL CHK-PUSH-MISS $want_code" <<<"$out"; then
    echo "    PROOF FAIL: no FATAL CHK-PUSH-MISS $want_code in the output"
    fails=$((fails + 1))
    return
  fi
  echo "    PROOF OK: exit $rc ${want_code}"
}

run_case "$cases/single-miss"     0 -
run_case "$cases/two-misses-halt" 0 -
run_case "$cases/missing"         2 PUSH-NOT-RECORDED
run_case "$cases/unmarked"        1 PUSH-INFRA-FAIL-UNMARKED
run_case "$cases/halted-on-first" 1 PUSH-HALTED-ON-FIRST
run_case "$cases/halt-missing"    1 PUSH-HALT-MISSING
run_case "$cases/unprovoked"      1 PUSH-HALT-UNPROVOKED
run_case "$cases/counter-wrong"   1 PUSH-COUNTER-WRONG
run_case "$cases/malformed"       1 PUSH-RECORD-MALFORMED

echo
if [ "$fails" -eq 0 ]; then
  echo "proof: $total/$total cases behaved"
  exit 0
fi
echo "proof: $fails of $total cases misbehaved"
exit 1
