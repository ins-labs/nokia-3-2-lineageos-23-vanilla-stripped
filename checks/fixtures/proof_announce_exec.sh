#!/usr/bin/env bash
# checks/fixtures/proof_announce_exec.sh - make CHK-ANNOUNCE-EXEC refuse, one way at a time.
#
# C6 says every action is announced before execution, with second-precision UTC+mono, the exact
# command and the expected effect. Each case below is the bypass scan's own announce file and
# process snapshot with one thing broken, and this script asserts the exit code and the named
# FATAL, printing the check's own output. The passing case comes first.
#
#   usage: checks/fixtures/proof_announce_exec.sh
#   exit:  0 when every case behaved, 1 when one did not
set -uo pipefail

here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
check="$repo/checks/check_announce_exec.py"
make="$here/announce-exec/make_case.py"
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
  out=$(python3 "$check" --announce "$dir/announce.jsonl" --snapshot "$dir/snapshot.json" 2>&1)
  rc=$?
  printf '%s\n' "$out" | sed 's/^/    /'
  if [ "$rc" != "$want_rc" ]; then
    echo "    PROOF FAIL: exit $rc, wanted $want_rc"
    fails=$((fails + 1))
    return
  fi
  if [ "$want_code" != "-" ] && ! printf '%s' "$out" | grep -q "FATAL CHK-ANNOUNCE-EXEC $want_code"; then
    echo "    PROOF FAIL: no FATAL CHK-ANNOUNCE-EXEC $want_code in the output"
    fails=$((fails + 1))
    return
  fi
  echo "    PROOF OK: exit $rc ${want_code}"
}

run_case pass-clean          0 -
run_case exec-not-recorded   1 ANN-EXEC-NOT-RECORDED
run_case exec-before-announce 1 ANN-ORDER
run_case cmd-mismatch        1 ANN-CMD-MISMATCH
run_case duplicate-id        1 ANN-ID-DUPLICATE
run_case fractional-utc      1 ANN-TIME-PRECISION
run_case missing-effect      1 ANN-SCHEMA
run_case no-snapshot         2 ANN-ARGS

echo
echo "$((total - fails))/$total cases behaved"
[ "$fails" -eq 0 ]
