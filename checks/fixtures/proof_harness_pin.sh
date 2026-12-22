#!/usr/bin/env bash
# checks/fixtures/proof_harness_pin.sh - make CHK-HARNESS-PIN refuse, one way at a time.
#
# A11 says the harness pin is the recorded baseline and a pin bump is its own variable. Each case
# below is a small tree that breaks exactly one of those, or leaves out the thing that would
# decide it, and this script asserts the exit code and the named FATAL, printing the check's own
# output. The passing case comes first, so the refusals are refusals and not a blanket no.
#
#   usage: checks/fixtures/proof_harness_pin.sh
#   exit:  0 when every case behaved, 1 when one did not
set -uo pipefail

here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
check="$repo/checks/check_harness_pin.py"
make="$here/harness-pin/make_tree.py"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

fails=0
total=0

run_case() { # case want_rc want_code
  local case_name=$1 want_rc=$2 want_code=$3 dir out rc
  total=$((total + 1))
  dir="$work/$case_name"
  python3 "$make" "$dir" "$case_name" >/dev/null || { echo "--- $case_name: make_tree failed"; fails=$((fails + 1)); return; }
  echo "--- $case_name"
  out=$(python3 "$check" --root "$dir" 2>&1)
  rc=$?
  printf '%s\n' "$out" | sed 's/^/    /'
  if [ "$rc" != "$want_rc" ]; then
    echo "    PROOF FAIL: exit $rc, wanted $want_rc"
    fails=$((fails + 1))
    return
  fi
  if [ "$want_code" != "-" ] && ! printf '%s' "$out" | grep -q "FATAL CHK-HARNESS-PIN $want_code"; then
    echo "    PROOF FAIL: no FATAL CHK-HARNESS-PIN $want_code in the output"
    fails=$((fails + 1))
    return
  fi
  echo "    PROOF OK: exit $rc ${want_code}"
}

run_case pass-baseline   0 -
run_case sha-drift       1 PIN-LITERAL-DRIFT
run_case url-drift       1 PIN-URL-DRIFT
run_case missing-triple  1 PIN-BASELINE-TRIPLE
run_case duplicate-key   1 PIN-BASELINE-DUPLICATE
run_case version-drift   1 PIN-VERSION-DRIFT
run_case unpinned-input  1 PIN-INPUT-UNPINNED
run_case not-sourced     1 PIN-NOT-SOURCED
run_case no-baseline     2 PIN-ARGS

echo
echo "$((total - fails))/$total cases behaved"
[ "$fails" -eq 0 ]
