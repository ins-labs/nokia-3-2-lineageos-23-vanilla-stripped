#!/usr/bin/env bash
# checks/fixtures/proof_acl_probe.sh - make CHK-ACL-PROBE refuse, one way at a time.
#
# B12 says the log agent is read-only on logs/, writable on replies/ only, and that a cross-write
# probe must fail before the lane starts. Each case below is a lane directory holding the probe's
# record and the lane's own log, with one thing broken. This asserts the exit code and the named
# FATAL and prints the check's own output. The passing case comes first.
#
#   usage: checks/fixtures/proof_acl_probe.sh
#   exit:  0 when every case behaved, 1 when one did not
set -uo pipefail

here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
check="$repo/checks/check_acl_probe.py"
cases="$here/acl-probe"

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
  if [ "$want_code" != "-" ] && ! grep -q "FATAL CHK-ACL-PROBE $want_code" <<<"$out"; then
    echo "    PROOF FAIL: no FATAL CHK-ACL-PROBE $want_code in the output"
    fails=$((fails + 1))
    return
  fi
  echo "    PROOF OK: exit $rc ${want_code}"
}

run_case "$cases/ok"            0 -
run_case "$cases/missing"       2 ACL-PROBE-MISSING
run_case "$cases/void"          1 ACL-PROBE-VOID
run_case "$cases/cross-allowed" 1 ACL-CROSS-WRITE-ALLOWED
run_case "$cases/reply-denied"  1 ACL-REPLY-WRITE-DENIED
run_case "$cases/incomplete"    1 ACL-INCOMPLETE
run_case "$cases/not-in-log"    1 ACL-NOT-IN-LANE-LOG
run_case "$cases/mode-writable" 1 ACL-MODE-WRITABLE

echo
if [ "$fails" -eq 0 ]; then
  echo "proof: $total/$total cases behaved"
  exit 0
fi
echo "proof: $fails of $total cases misbehaved"
exit 1
