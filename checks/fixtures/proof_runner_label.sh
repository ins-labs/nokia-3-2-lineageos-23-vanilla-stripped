#!/usr/bin/env bash
# checks/fixtures/proof_runner_label.sh - make CHK-RUNNER-LABEL refuse, one way at a time.
#
# A12 says x86 forbidden, arm64 only, TCG no KVM. Each case under checks/fixtures/runner-label/ is
# a lane directory whose recorded facts break exactly one of those, or leave out the fact that
# would decide it, and this script asserts the exit code and the named FATAL, printing the check's
# own output. The passing case comes first so the refusals are refusals, not a blanket no.
#
#   usage: checks/fixtures/proof_runner_label.sh
#   exit:  0 when every case behaved, 1 when one did not
set -uo pipefail

here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
check="$repo/checks/check_runner_label.py"
cases="$here/runner-label"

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
  if [ "$want_code" != "-" ] && ! printf '%s' "$out" | grep -q "FATAL CHK-RUNNER-LABEL $want_code"; then
    echo "    PROOF FAIL: no FATAL CHK-RUNNER-LABEL $want_code in the output"
    fails=$((fails + 1))
    return
  fi
  if [ "$want_code" = "-" ]; then
    echo "    PROOF OK: exit $rc"
  else
    echo "    PROOF OK: exit $rc $want_code"
  fi
}

run_case "$cases/pass-control"     0 -
run_case "$cases/x86-runner"       1 RUNNER-X86
run_case "$cases/other-arch"       1 RUNNER-NOT-ARM64
run_case "$cases/runner-kvm"       1 RUNNER-KVM
run_case "$cases/accel-unknown"    1 RUNNER-ACCEL-UNKNOWN
run_case "$cases/guest-x86"        1 GUEST-NOT-ARM64
run_case "$cases/guest-kvm"        1 GUEST-KVM
run_case "$cases/accel-conflict"   1 ACCEL-CONFLICT
run_case "$cases/missing-runner"   1 RUNNER-FACTS-MISSING
run_case "$cases/missing-guest"    1 GUEST-FACTS-MISSING
run_case "$cases/missing-key"      1 FACT-MISSING
run_case "$cases/unparseable"      1 RUNNER-FACTS-UNPARSEABLE

# The other reading of A12 is available and says so: an x86 host running an arm64 guest under TCG
# is admitted only when asked for, and the run prints why.
run_case "$cases/x86-runner"       0 - --allow-x86-host

total=$((total + 1))
echo "--- no lane directory"
out=$(python3 "$check" "$cases/does-not-exist" 2>&1)
rc=$?
printf '%s\n' "$out" | sed 's/^/    /'
if [ "$rc" = 2 ] && printf '%s' "$out" | grep -q "FATAL CHK-RUNNER-LABEL RUNNER-ARGS"; then
  echo "    PROOF OK: exit 2 RUNNER-ARGS"
else
  echo "    PROOF FAIL: exit $rc, wanted 2 RUNNER-ARGS"
  fails=$((fails + 1))
fi

echo
echo "$((total - fails))/$total cases behaved"
[ "$fails" -eq 0 ]
