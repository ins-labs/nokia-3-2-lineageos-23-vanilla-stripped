#!/usr/bin/env bash
# checks/fixtures/proof_verdict.sh - make CHK-VERDICT refuse, one way at a time.
#
# B13 says the verdict document is atomic and carries a full schema, and C17 says a missing, stale
# or unparseable verdict is a failure rather than a quiet pass. Each case below is a lane directory
# holding a verdict.json and the pass's milestone clock, with one thing broken, and this script
# asserts the exit code and the named FATAL, printing the check's own output. The passing case
# comes first, and a pass that FAILED with a FAIL verdict is a passing case too: the document has
# to be able to say so.
#
#   usage: checks/fixtures/proof_verdict.sh
#   exit:  0 when every case behaved, 1 when one did not
set -uo pipefail

here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
check="$repo/checks/check_verdict.py"
cases="$here/verdict"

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
  if [ "$want_code" != "-" ] && ! grep -q "FATAL CHK-VERDICT $want_code" <<<"$out"; then
    echo "    PROOF FAIL: no FATAL CHK-VERDICT $want_code in the output"
    fails=$((fails + 1))
    return
  fi
  echo "    PROOF OK: exit $rc ${want_code}"
}

run_case "$cases/pass-control"      0 -
run_case "$cases/pass-failed"       0 -
run_case "$cases/no-clocks"         0 -
run_case "$cases/missing"           2 VERDICT-MISSING
run_case "$cases/unparseable"       1 VERDICT-UNPARSEABLE
run_case "$cases/torn-tmp"          1 VERDICT-NOT-ATOMIC
run_case "$cases/schema-no-stamp"   1 VERDICT-SCHEMA
run_case "$cases/schema-no-phases"  1 VERDICT-SCHEMA
run_case "$cases/unknown-value"     1 VERDICT-UNKNOWN-VALUE
run_case "$cases/stale"             1 VERDICT-STALE
run_case "$cases/contradicts"       1 VERDICT-CONTRADICTS-EXIT

echo
echo "$((total - fails))/$total cases behaved"
[ "$fails" -eq 0 ]
