#!/usr/bin/env bash
# checks/fixtures/proof_loki_push.sh - make CHK-LOKI-PUSH refuse, one way at a time.
#
# B15 says every captured line is pushed to Loki and three failed pushes in a row halt the pass.
# Each case below is a lane directory holding the shipper's own record (loki-push.log), its final
# status line and, where the case is a halt, the marker it wrote; one thing is broken in each.
# This asserts the exit code and the named FATAL and prints the check's own output. The passing
# cases come first: a lane that pushed everything, and a lane that halted at three and recorded it.
#
#   usage: checks/fixtures/proof_loki_push.sh
#   exit:  0 when every case behaved, 1 when one did not
set -uo pipefail

here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
check="$repo/checks/check_loki_push.py"
cases="$here/loki-push"

fails=0
total=0

run_case() { # dir want_rc want_code [repo]
  local dir=$1 want_rc=$2 want_code=$3 vault=${4:-$cases/repo-vault} out rc
  total=$((total + 1))
  echo "--- $(basename "$dir")"
  out=$(python3 "$check" "$dir" --repo "$vault" 2>&1)
  rc=$?
  printf '%s\n' "$out" | sed 's/^/    /'
  if [ "$rc" != "$want_rc" ]; then
    echo "    PROOF FAIL: exit $rc, wanted $want_rc"
    fails=$((fails + 1))
    return
  fi
  if [ "$want_code" != "-" ] && ! grep -q "FATAL CHK-LOKI-PUSH $want_code" <<<"$out"; then
    echo "    PROOF FAIL: no FATAL CHK-LOKI-PUSH $want_code in the output"
    fails=$((fails + 1))
    return
  fi
  echo "    PROOF OK: exit $rc ${want_code}"
}

run_case "$cases/clean"            0 -
run_case "$cases/three-fails-halt" 0 -
run_case "$cases/missing"          2 LOKI-NOT-RECORDED
run_case "$cases/push-off"         2 LOKI-PUSH-OFF
run_case "$cases/counter-wrong"    1 LOKI-COUNTER-WRONG
run_case "$cases/halt-missing"     1 LOKI-HALT-MISSING
run_case "$cases/halt-unprovoked"  1 LOKI-HALT-UNPROVOKED
run_case "$cases/dropped"          1 LOKI-LINES-DROPPED
run_case "$cases/malformed"        1 LOKI-RECORD-MALFORMED
run_case "$cases/clean"            1 LOKI-TOKEN-NOT-VAULT "$cases/repo-inline"

echo
if [ "$fails" -eq 0 ]; then
  echo "proof: $total/$total cases behaved"
  exit 0
fi
echo "proof: $fails of $total cases misbehaved"
exit 1
