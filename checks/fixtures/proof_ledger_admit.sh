#!/usr/bin/env bash
# checks/fixtures/proof_ledger_admit.sh - make CHK-LEDGER-ADMIT refuse, one violation at a time.
#
# A check nobody has seen refuse is a check that may only ever pass. Each case under
# checks/fixtures/ledger-admit/ is a lane directory with exactly one thing wrong with the entry
# it proposes; this script runs the real check against each and asserts the exit code and the
# named FATAL, printing the check's own output so the refusal is visible, not asserted.
#
#   usage: checks/fixtures/proof_ledger_admit.sh
#   exit:  0 when every case behaved, 1 when one did not
set -uo pipefail

here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
check="$repo/checks/check_ledger_admit.py"
cases="$here/ledger-admit"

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
  if [ "$want_code" != "-" ] && ! printf '%s' "$out" | grep -q "FATAL CHK-LEDGER-ADMIT $want_code"; then
    echo "    PROOF FAIL: no FATAL CHK-LEDGER-ADMIT $want_code in the output"
    fails=$((fails + 1))
    return
  fi
  if [ "$want_code" = "-" ]; then
    echo "    PROOF OK: exit $rc"
  else
    echo "    PROOF OK: exit $rc $want_code"
  fi
}

run_case "$cases/pass-variant"      0 -
run_case "$cases/pass-control"      0 -
run_case "$cases/dup-inflight"      1 LEDGER-DUP-INFLIGHT
run_case "$cases/dup-existing"      1 LEDGER-DUP-EXISTING
run_case "$cases/diff-multi"        1 LEDGER-DIFF-MULTI
run_case "$cases/diff-none"         1 LEDGER-DIFF-NONE
run_case "$cases/diff-other"        1 LEDGER-DIFF-OTHER
run_case "$cases/variable-unknown"  1 LEDGER-VARIABLE-UNKNOWN
run_case "$cases/parent-unknown"    1 LEDGER-PARENT-UNKNOWN
run_case "$cases/schema-missing"    1 LEDGER-SCHEMA
run_case "$cases/bad-artifact-hash" 1 LEDGER-SCHEMA
run_case "$cases/config-conflict"   1 LEDGER-CONFIG-CONFLICT
run_case "$cases/no-config"         1 LEDGER-NO-CONFIG

# DEF-3's clauses, one planted fault each. The config map is now the thing the recorded hash
# commits to, so each way of making the map not the map DEF-3 describes is its own case.
run_case "$cases/config-sha-wrong"      1 LEDGER-CONFIG-SHA
run_case "$cases/parent-sha-wrong"      1 LEDGER-PARENT-SHA
run_case "$cases/config-excluded-key"   1 LEDGER-CONFIG-EXCLUDED-KEY
run_case "$cases/config-run-identity"   1 LEDGER-CONFIG-RUN-IDENTITY
run_case "$cases/config-float"          1 LEDGER-CONFIG-TYPE
run_case "$cases/keyset-variant"        1 LEDGER-KEYSET
run_case "$cases/empty-config"          1 LEDGER-NO-CONFIG

# The check itself, when its input is not there at all: exit 2, never a silent pass.
empty=$(mktemp -d)
run_case "$empty" 2 LEDGER-MISSING
rm -rf "$empty"

echo
echo "$((total - fails))/$total cases behaved"
[ "$fails" -eq 0 ]
