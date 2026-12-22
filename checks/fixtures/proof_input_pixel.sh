#!/usr/bin/env bash
# checks/fixtures/proof_input_pixel.sh - make CHK-INPUT-PIXEL refuse, one way at a time.
#
# A15 says realtime is a post-boot-chosen input producing a pixel change, and that a scripted tap
# or a root shell is insufficient. Each case below is a qmp-evidence directory whose record breaks
# one of those, and this script asserts the exit code and the named FATAL, printing the check's own
# output. The passing case comes first.
#
#   usage: checks/fixtures/proof_input_pixel.sh
#   exit:  0 when every case behaved, 1 when one did not
set -uo pipefail

here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
check="$repo/checks/check_input_pixel.py"
make="$here/input-pixel/make_case.py"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

fails=0
total=0

run_case() { # case want_rc want_code
  local case_name=$1 want_rc=$2 want_code=$3 dir out rc
  total=$((total + 1))
  dir="$work/$case_name"
  python3 "$make" "$dir" "$case_name" >/dev/null || { echo "--- $case_name: make_case failed"; fails=$((fails + 1)); return; }
  echo "--- $case_name"
  out=$(python3 "$check" "$dir" 2>&1)
  rc=$?
  printf '%s\n' "$out" | sed 's/^/    /'
  if [ "$rc" != "$want_rc" ]; then
    echo "    PROOF FAIL: exit $rc, wanted $want_rc"
    fails=$((fails + 1))
    return
  fi
  if [ "$want_code" != "-" ] && ! printf '%s' "$out" | grep -q "FATAL CHK-INPUT-PIXEL $want_code"; then
    echo "    PROOF FAIL: no FATAL CHK-INPUT-PIXEL $want_code in the output"
    fails=$((fails + 1))
    return
  fi
  echo "    PROOF OK: exit $rc ${want_code}"
}

run_case pass-control        0 -
run_case no-pre-frame        1 IP-PRE-FRAME
run_case page-not-drawn      1 IP-PAGE-NOT-DRAWN
run_case no-input            1 IP-NOT-QMP
run_case input-before-frame  1 IP-ORDER
run_case no-post-frame       1 IP-POST-FRAME
run_case no-change           1 IP-NO-CHANGE
run_case same-page           1 IP-SAME-PAGE
run_case guest-side-input    1 IP-GUEST-SIDE-INPUT
run_case frame-missing       1 IP-FRAME-MISSING
run_case transport-error     1 IP-INPUT-ERROR
run_case missing-record      2 IP-EVIDENCE-MISSING

echo
echo "$((total - fails))/$total cases behaved"
[ "$fails" -eq 0 ]
