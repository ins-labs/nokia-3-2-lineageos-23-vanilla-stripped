#!/usr/bin/env bash
# checks/fixtures/proof_nonff_step.sh - the CI step's decision, taken from the workflow itself.
#
# Run 51051212053 failed at CHK-NON-FF-DENY and nobody could say why: the check had learned to
# distinguish "cannot decide" (exit 2) from "refused" (exit 1), and the step around it still treated
# every non-zero exit as a refusal. A check and its caller have to agree, so this proof runs the
# step's own `case` block - extracted from the workflow file, not copied - against each exit code.
#
#   usage: checks/fixtures/proof_nonff_step.sh
#   exit:  0 when every case behaved, 1 when one did not
set -uo pipefail

here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
wf="$repo/.github/workflows/rule-enforcement.yml"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

fails=0
total=0
report() {  # report <name> <expected exit> <actual exit>
  total=$((total + 1))
  if [ "$2" -eq "$3" ]; then echo "    exit: $3 (expected $2)  PASS"
  else echo "    exit: $3 (expected $2)  FAIL"; fails=$((fails + 1)); fi
}

# The case block, from the CHK-NON-FF-DENY step, verbatim.
awk '/name: CHK-NON-FF-DENY/{f=1} f&&/case "\$rc" in/{g=1} g{print} g&&/^          esac/{exit}' \
  "$wf" | sed 's/^          //' > "$work/step-case.sh"
if [ ! -s "$work/step-case.sh" ]; then
  echo "proof: could not extract the step's case block from $wf" >&2
  exit 1
fi
echo "== the step's decision, extracted from the workflow"
sed 's/^/    /' "$work/step-case.sh"
echo

run_case() {  # run_case <name> <rc> <expected>
  local name=$1 rc=$2 expected=$3 got
  ( set -uo pipefail; rc=$rc; . "$work/step-case.sh" ) > "$work/$name.out" 2>&1
  got=$?
  sed 's/^/    /' "$work/$name.out" | head -3
  report "$name" "$expected" "$got"
  echo
}

# 0 is a fast-forward: the step passes
run_case fast-forward 0 0
# 1 is a refusal: the step fails
run_case refused 1 1
# 2 is "cannot decide". With fetch-depth 0 that means the commit is gone from every ref, which is
# the shape C3 refuses - so the step refuses too, and says which answer it got.
run_case cannot-decide 2 1

echo "proof: $((total - fails))/$total cases behaved"
[ "$fails" -eq 0 ]
