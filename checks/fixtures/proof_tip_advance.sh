#!/usr/bin/env bash
# checks/fixtures/proof_tip_advance.sh - make CHK-TIP-ADVANCE refuse, one way at a time.
#
# C2 says the feed branch pushes every 60 s or 64 KiB, and that what it publishes only grows. Each
# case below is a real throwaway branch with the pushes C2 talks about, built and captured by
# checks/fixtures/tip-advance/make_capture.sh, and this script asserts the exit code and the named
# FATAL, printing the check's own output. The passing case comes first.
#
#   usage: checks/fixtures/proof_tip_advance.sh
#   exit:  0 when every case behaved, 1 when one did not
set -uo pipefail

here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
check="$repo/checks/check_tip_advance.py"
capture="$repo/checks/capture_tips.sh"
make="$here/tip-advance/make_capture.sh"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

fails=0
total=0

report() { # out rc want_rc want_code
  local out=$1 rc=$2 want_rc=$3 want_code=$4
  printf '%s\n' "$out" | sed 's/^/    /'
  if [ "$rc" != "$want_rc" ]; then
    echo "    PROOF FAIL: exit $rc, wanted $want_rc"
    fails=$((fails + 1))
    return
  fi
  if [ "$want_code" != "-" ] && ! grep -q "FATAL CHK-TIP-ADVANCE $want_code" <<<"$out"; then
    echo "    PROOF FAIL: no FATAL CHK-TIP-ADVANCE $want_code in the output"
    fails=$((fails + 1))
    return
  fi
  echo "    PROOF OK: exit $rc ${want_code}"
}

run_generated() { # case want_rc want_code
  local case_name=$1 want_rc=$2 want_code=$3 dir out rc
  total=$((total + 1))
  dir="$work/$case_name"
  echo "--- $case_name"
  if ! bash "$make" "$dir" "$case_name" >/dev/null 2>"$work/make.err"; then
    echo "    PROOF FAIL: make_capture failed: $(tail -1 "$work/make.err")"
    fails=$((fails + 1))
    return
  fi
  out=$(python3 "$check" "$dir/capture.tsv" 2>&1)
  rc=$?
  report "$out" "$rc" "$want_rc" "$want_code"
}

run_file() { # file want_rc want_code
  local file=$1 want_rc=$2 want_code=$3 out rc
  total=$((total + 1))
  echo "--- $(basename "$file")"
  out=$(python3 "$check" "$file" 2>&1)
  rc=$?
  report "$out" "$rc" "$want_rc" "$want_code"
}

# The passing case first, so the refusals are refusals and not a blanket no.
run_generated pass-control        0 -
run_generated single-commit       0 -
# C2 gives the feed two bounds and either being due obliges a push: a big push inside the clock is
# fine, a gap in which nothing was committed is not late, and a long gap that then published the
# size bound's worth is the feed going silent with a push owed. The numbers in big-jump are
# synthetic on purpose - an earlier version labelled them as lane-7's, and lane-7's real maximum
# gap is 166 s across its own flash and reboot, not the twelve minutes a cached read reported.
run_generated big-jump-on-time    0 -
run_generated quiet-gap           0 -
run_generated big-jump            1 TIP-GAP-TOO-LONG
run_generated gap-too-long        1 TIP-GAP-LATE
run_generated not-append-only     1 TIP-NOT-APPEND-ONLY
run_generated chain-broken        1 TIP-CHAIN-BROKEN
run_generated clock-backwards     1 TIP-CLOCK-BACKWARDS
run_generated empty-branch        2 TIP-CAPTURE-EMPTY
run_file "$here/tip-advance/unparseable.tsv" 2 TIP-CAPTURE-UNPARSEABLE
run_file "$here/tip-advance/stale-tip.tsv"   2 TIP-CAPTURE-STALE
run_file "$work/does-not-exist.tsv"          2 TIP-CAPTURE-MISSING

# The capture is half of this row: a capture that read the wrong branch would decide nothing.
total=$((total + 1))
echo "--- the capture refuses a branch that is not there"
out=$(bash "$capture" "$work/pass-control/repo" run-logs/does-not-exist logs/run-1-control.log 2>&1)
rc=$?
report "$out" "$rc" 2 CAPTURE-BRANCH

echo
echo "$((total - fails))/$total cases behaved"
[ "$fails" -eq 0 ]
