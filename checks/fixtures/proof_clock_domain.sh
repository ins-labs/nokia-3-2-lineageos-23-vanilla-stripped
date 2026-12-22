#!/usr/bin/env bash
# checks/fixtures/proof_clock_domain.sh - make CHK-CLOCK-DOMAIN refuse, one way at a time.
#
# B9 is "Host monotonic is only latency clock; guest timestamps never subtracted". Each case below
# is a lane directory holding phase-clocks.tsv, milestones.txt and phases.txt as a pass writes them,
# on the clocks a real lane showed: the guest running about 1.6x the host, so the same wait reads
# 811 s on the host and 1295 s on the guest. One thing is broken in each case, and every refusal
# has to name the milestone pair and both clocks.
#
#   usage: checks/fixtures/proof_clock_domain.sh
#   exit:  0 when every case behaved, 1 when one did not
set -uo pipefail

here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
check="$repo/checks/check_clock_domain.py"
cases="$here/clock-domain"

fails=0
total=0

run_case() { # dir want_rc want_code want_text
  local dir=$1 want_rc=$2 want_code=$3 want_text=${4:-} out rc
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
  if [ "$want_code" != "-" ] && ! grep -q "FATAL CHK-CLOCK-DOMAIN $want_code" <<<"$out"; then
    echo "    PROOF FAIL: no FATAL CHK-CLOCK-DOMAIN $want_code in the output"
    fails=$((fails + 1))
    return
  fi
  if [ -n "$want_text" ] && ! grep -qF "$want_text" <<<"$out"; then
    echo "    PROOF FAIL: the refusal does not name '$want_text'"
    fails=$((fails + 1))
    return
  fi
  echo "    PROOF OK: exit $rc ${want_code}"
}

run_case "$cases/ok-host-wait"     0 -
run_case "$cases/no-wait-lines"    0 -
run_case "$cases/unobserved-guest" 0 -
run_case "$cases/not-recorded"     2 CLOCK-NOT-RECORDED
run_case "$cases/backwards"        1 CLOCK-HOST-BACKWARDS "the host clock went backwards"
run_case "$cases/guest-subtracted" 1 CLOCK-GUEST-SUBTRACTED "settle-start 2026-12-22T09:31:53Z -> settle-ended 2026-12-22T09:45:24Z"
run_case "$cases/guest-subtracted" 1 CLOCK-GUEST-SUBTRACTED "host delta 811s, guest delta 1295.13s"
run_case "$cases/mismatch"         1 CLOCK-DURATION-MISMATCH "host delta 811s"

echo
if [ "$fails" -eq 0 ]; then
  echo "proof: $total/$total cases behaved"
  exit 0
fi
echo "proof: $fails of $total cases misbehaved"
exit 1
