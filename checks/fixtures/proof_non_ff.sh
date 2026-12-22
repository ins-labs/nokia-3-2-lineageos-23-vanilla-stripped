#!/usr/bin/env bash
# checks/fixtures/proof_non_ff.sh - make CHK-NON-FF-DENY refuse a branch that lost commits.
#
# C3 is tamper detection, so the check has to be seen refusing the shape it exists for. Two of the
# cases here are built in a real git repository this script owns, because the capture's whole job is
# the one question that needs git; the rest are synthetic captures, because the decision must not
# depend on a repository existing.
#
#   usage: checks/fixtures/proof_non_ff.sh
#   exit:  0 when every case behaved, 1 when one did not
set -uo pipefail

here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
capture="$repo/checks/capture_ff_chain.sh"
check="$repo/checks/check_non_ff.py"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

fails=0
total=0
report() {  # report <name> <expected exit> <actual exit>
  total=$((total + 1))
  if [ "$2" -eq "$3" ]; then echo "    exit: $3 (expected $2)  PASS"
  else echo "    exit: $3 (expected $2)  FAIL"; fails=$((fails + 1)); fi
}
named() {  # named <file> <pattern> <what>
  total=$((total + 1))
  if grep -q "$2" "$1"; then echo "    $3  PASS"; else echo "    $3  FAIL"; fails=$((fails + 1)); fi
}

# a three-commit repository, then the three moves a branch is allowed and not allowed to make
mkdir -p "$work/repo"
( cd "$work/repo"
  git init -q .
  git config user.email proof@example.invalid
  git config user.name proof
  echo one > f; git add f; git commit -qm "one"
  echo two >> f; git commit -qam "two"
  echo three >> f; git commit -qam "three"
) || { echo "proof: git setup failed" >&2; exit 1; }

echo "== a fast-forward: one commit added on top"
( cd "$work/repo" && echo four >> f && git commit -qam "four" )
base=$( git -C "$work/repo" rev-parse HEAD~1 )
"$capture" "$work/repo" "$base" HEAD > "$work/ff.txt"
python3 "$check" "$work/ff.txt" > "$work/ff.out" 2>&1; rc=$?
sed 's/^/    /' "$work/ff.out"; report fast-forward 0 "$rc"
echo

echo "== the same branch after a rewrite: the recorded tip is gone from its history"
( cd "$work/repo" && git reset -q --hard HEAD~2 && echo rewritten > f && git commit -qam "rewritten" )
"$capture" "$work/repo" "$base" HEAD > "$work/rewrite.txt"
python3 "$check" "$work/rewrite.txt" > "$work/rewrite.out" 2>&1; rc=$?
sed 's/^/    /' "$work/rewrite.out"; report rewrite 1 "$rc"
named "$work/rewrite.out" 'NON-FF-DENY' "the finding names the row"
echo

echo "== a branch that no longer resolves: not a pass, an unanswered question"
"$capture" "$work/repo" "$base" does-not-exist > "$work/missing.txt"
python3 "$check" "$work/missing.txt" > "$work/missing.out" 2>&1; rc=$?
sed 's/^/    /' "$work/missing.out"; report missing-branch 2 "$rc"
echo

echo "== a recorded tip the checkout does not hold: cannot decide, not a refusal"
# The shape run 51050605678 hit: a shallow clone has the pushed tip and not the tip before it, and
# asking merge-base about a missing object answers "no", which reads exactly like a rewrite.
"$capture" "$work/repo" 1111111111111111111111111111111111111111 HEAD > "$work/absent.txt"
python3 "$check" "$work/absent.txt" > "$work/absent.out" 2>&1; rc=$?
sed 's/^/    /' "$work/absent.out"; report absent-recorded-tip 2 "$rc"
named "$work/absent.out" 'NON-FF-UNKNOWN' "the finding says it cannot decide"
echo

echo "== a capture with no header: nothing to decide"
printf 'deadbeef 0000000 1 something\n' > "$work/noheader.txt"
python3 "$check" "$work/noheader.txt" > "$work/noheader.out" 2>&1; rc=$?
sed 's/^/    /' "$work/noheader.out"; report no-header 2 "$rc"
echo

echo "== a capture with a row that is not a row"
printf '# non-ff capture: branch=b recorded_tip=aaa new_tip=bbb ancestor=yes\nnot a row at all\n' \
  > "$work/badrow.txt"
python3 "$check" "$work/badrow.txt" > "$work/badrow.out" 2>&1; rc=$?
sed 's/^/    /' "$work/badrow.out"; report bad-row 2 "$rc"
echo

echo "proof: $((total - fails))/$total cases behaved"
[ "$fails" -eq 0 ]
