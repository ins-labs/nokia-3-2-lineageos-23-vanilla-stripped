#!/usr/bin/env bash
# checks/fixtures/proof_g05_present.sh - make CHK-G05-PRESENT refuse, one way at a time.
#
# A10 says the G-05 winning config is present in every non-ablation lane. Each case below is a
# small tree where one piece of that config is missing, weakened, or replaced by an ablation as
# the default, and this script asserts the exit code and the named FATAL, printing the check's own
# output. The passing case comes first, so the refusals are refusals and not a blanket no.
#
#   usage: checks/fixtures/proof_g05_present.sh
#   exit:  0 when every case behaved, 1 when one did not
set -uo pipefail

here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
check="$repo/checks/check_g05_present.py"
make="$here/g05-present/make_tree.py"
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
  if [ "$want_code" != "-" ] && ! printf '%s' "$out" | grep -q "FATAL CHK-G05-PRESENT $want_code"; then
    echo "    PROOF FAIL: no FATAL CHK-G05-PRESENT $want_code in the output"
    fails=$((fails + 1))
    return
  fi
  echo "    PROOF OK: exit $rc ${want_code}"
}

run_case pass-workflow      0 -
run_case vndk-default-off   1 G05-VNDK-DEFAULT
run_case vndk-unwired       1 G05-VNDK-WIRED
run_case vndk-not-applied   1 G05-VNDK-APPLIED
run_case inject-default-off 1 G05-INJECT-DEFAULT
run_case inject-not-wired   1 G05-INJECT-WIRED
run_case statsd-broad       1 G05-STATSD-ONLY
run_case ldpath-broad       1 G05-LDPATH-NOT-STATSD-ONLY
run_case rc-unused          1 G05-RC-UNUSED
run_case missing-workflow   2 G05-ARGS

echo
echo "$((total - fails))/$total cases behaved"
[ "$fails" -eq 0 ]
