#!/usr/bin/env bash
# checks/fixtures/proof_check_modes.sh - the gate refuses a check it cannot run.
#
# On 2026-12-22 a new check landed as mode 100644. CI refused the tree at CHK-CHECKS-EXECUTABLE,
# step 7 of 20, while `checks/coverage.py` passed the same tree: the gate digested the file, saw a
# registered check with an invoker, and never asked whether anything could execute it. A gate that
# passes a tree CI will refuse is worse than no gate, because it is the thing everyone trusts
# before pushing.
#
# This proof plants that exact defect and requires the gate to name it. It works in a copy, never
# in the tree it is proving.
#
#   usage: checks/fixtures/proof_check_modes.sh
#   exit:  0 when both cases behaved, 1 when one did not
set -uo pipefail

here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

fails=0
total=0
report() {  # report <name> <expected exit> <actual exit>
  total=$((total + 1))
  if [ "$2" -eq "$3" ]; then echo "    exit: $3 (expected $2)  PASS"
  else echo "    exit: $3 (expected $2)  FAIL"; fails=$((fails + 1)); fi
}

echo "== the tree as it stands: the gate passes it"
( cd "$repo" && python3 checks/coverage.py > "$work/clean.out" 2>&1 ); rc=$?
report clean 0 "$rc"
echo

echo "== one registered check whose INDEX mode is 100644: the gate names it"
# The index, not the working tree: that is the mode CI receives. `chmod -x` alone would leave a
# permissive local checkout looking broken while the committed tree stays runnable, and the reverse
# - a checkout that drops the bit while the index is 755 - must not fail the gate either.
cp -a "$repo" "$work/modes" || { echo "proof: copy failed" >&2; exit 1; }
( cd "$work/modes" && git update-index --chmod=-x checks/check_publisher_timer.py )
( cd "$work/modes" && python3 checks/coverage.py > "$work/modes.out" 2>&1 ); rc=$?
sed 's/^/    /' "$work/modes.out" | grep -E 'CHECK-NOT-EXECUTABLE|FAIL' | head -3
report mode-stripped 39 "$rc"
total=$((total + 1))
if grep -q 'CHECK-NOT-EXECUTABLE check CHK-PUBLISHER-OWN-TIMER' "$work/modes.out"; then
  echo "    the finding names the check  PASS"
else
  echo "    the finding names the check  FAIL"; fails=$((fails + 1))
fi

echo "== the working-tree bit dropped, the index intact: still runnable where it counts"
cp -a "$repo" "$work/treebit" || { echo "proof: copy failed" >&2; exit 1; }
chmod -x "$work/treebit/checks/check_publisher_timer.py"
( cd "$work/treebit" && python3 checks/coverage.py > "$work/treebit.out" 2>&1 ); rc=$?
report working-tree-bit-only 0 "$rc"
echo

echo "proof: $((total - fails))/$total cases behaved"
[ "$fails" -eq 0 ]
