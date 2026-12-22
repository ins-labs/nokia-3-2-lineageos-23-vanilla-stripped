#!/usr/bin/env bash
# checks/fixtures/proof_tests_runner.sh - make tests/run-all.sh fail for the right reasons.
#
# A runner is the one piece of CI whose failure mode is silence: if it looks in the wrong place it
# finds nothing, exits 0, and every claim of "tests pass" becomes a claim about an empty set. That
# is how the 22 test directories under tests/ ran for nobody, and how a red case in
# tests/win-evidence-exit sat in a branch pushed twice.
#
#   usage: checks/fixtures/proof_tests_runner.sh
#   exit:  0 when every case behaved, 1 when one did not
set -uo pipefail

here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
runner="$repo/tests/run-all.sh"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

fails=0
total=0
report() {  # report <what> <expected exit> <actual exit>
  total=$((total + 1))
  if [ "$2" -eq "$3" ]; then echo "    $1: exit $3  PASS"
  else echo "    $1: exit $3 (expected $2)  FAIL"; fails=$((fails + 1)); fi
}
named() {  # named <file> <pattern> <what>
  total=$((total + 1))
  if grep -q -- "$2" "$1"; then echo "    $3  PASS"
  else echo "    $3  FAIL"; sed 's/^/      | /' "$1" | tail -6; fails=$((fails + 1)); fi
}

mk() {  # mk <dir> <name> <exit code>  -> a test file that exits with that code
  mkdir -p "$1"
  printf 'import sys\nprint("case %s")\nsys.exit(%s)\n' "$2" "$3" > "$1/test_$2.py"
}

echo "=== two green tests under the minimum is a failure, not a pass"
mk "$work/a/one" one 0
mk "$work/a/two" two 0
bash "$runner" "$work/a" 20 > "$work/a.out" 2>&1; report "two files, minimum 20" 1 "$?"
named "$work/a.out" 'a runner that finds nothing must not pass' "it says why, in the CI's own words"
named "$work/a.out" 'test files found: 2' "it reports what it found"

echo "=== an empty tree is a failure"
mkdir -p "$work/empty"
bash "$runner" "$work/empty" 1 > "$work/empty.out" 2>&1; report "empty tree" 1 "$?"
named "$work/empty.out" 'test files found: 0' "it reports zero rather than silence"

echo "=== every green test passes, and the count is stated"
mk "$work/b/one" one 0
mk "$work/b/two" two 0
bash "$runner" "$work/b" 2 > "$work/b.out" 2>&1; report "two files, minimum 2" 0 "$?"
named "$work/b.out" 'ALL TESTS PASSED (2 files)' "it says how many it ran"

echo "=== one red test fails the run, and is named"
mk "$work/c/one" one 0
mk "$work/c/two" two 3
bash "$runner" "$work/c" 2 > "$work/c.out" 2>&1; report "one red of two" 1 "$?"
named "$work/c.out" 'FAILED: .*test_two.py' "the red file is named"
named "$work/c.out" 'TESTS FAILED (2 files' "the summary says failed"

echo "=== a red test does not stop the ones after it"
mk "$work/d/a" a 0
mk "$work/d/b" b 1
mk "$work/d/c" c 0
bash "$runner" "$work/d" 3 > "$work/d.out" 2>&1; report "three files, middle red" 1 "$?"
total_ran=$(grep -c '^===== ' "$work/d.out")
total=$((total + 1))
if [ "$total_ran" -eq 3 ]; then echo "    all three ran despite the red one  PASS"
else echo "    all three ran despite the red one  FAIL (ran $total_ran)"; fails=$((fails + 1)); fi

echo "=== the real tree, counted"
bash "$runner" "$repo/tests" 20 > "$work/real.out" 2>&1; rc=$?
found=$(grep -o 'test files found: [0-9]*' "$work/real.out" | head -1)
report "the repository's own tests ($found)" 0 "$rc"

echo
if [ "$fails" -eq 0 ]; then echo "PROOF OK: $total checks"; exit 0; fi
echo "PROOF FAIL: $fails of $total checks"; exit 1
