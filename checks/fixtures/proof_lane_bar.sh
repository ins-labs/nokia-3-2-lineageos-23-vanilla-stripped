#!/usr/bin/env bash
# checks/fixtures/proof_lane_bar.sh - make the lane bar refuse, one way at a time, then admit.
#
# The lane bar is the ruling that a lane starts when the plan rows its own steps rely on are
# enforced, not when the plan is 79/79. A bar nobody has seen refuse is a bar that admits
# everything, so every refusal below is planted on purpose and the check's own output is printed,
# not summarised. The refusals come first; the admitted lane comes last, because a bar that only
# ever refuses is as useless as one that only ever passes.
#
# Nothing in the repo is touched. Every manifest is read where it sits; the one case that has to
# move the plan under the gate passes --rules-file.
#
#   usage: checks/fixtures/proof_lane_bar.sh
#   exit:  0 when every case behaved, 1 when one did not
set -uo pipefail

here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
cases="$here/lane-bar"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

fails=0
total=0
out=""

run_case() { # label want_rc want_code -- gate args
  local label=$1 want_rc=$2 want_code=$3
  shift 3
  total=$((total + 1))
  echo "--- $label"
  out=$( cd "$repo" && python3 checks/coverage.py "$@" 2>&1 )
  local rc=$?
  printf '%s\n' "$out" | sed 's/^/    /'
  if [ "$rc" != "$want_rc" ]; then
    echo "    PROOF FAIL: exit $rc, wanted $want_rc"
    fails=$((fails + 1))
    return
  fi
  if [ "$want_code" != "-" ] && ! grep -q "FATAL COVERAGE-LANE $want_code" <<<"$out"; then
    echo "    PROOF FAIL: no FATAL COVERAGE-LANE $want_code in the output"
    fails=$((fails + 1))
    return
  fi
  echo "    PROOF OK: exit $rc $want_code"
}

expect() { # description pattern
  total=$((total + 1))
  if grep -q -- "$2" <<<"$out"; then
    echo "    PROOF OK: $1"
  else
    echo "    PROOF FAIL: $1 (no '$2' in the output)"
    fails=$((fails + 1))
  fi
}

refute() { # description pattern
  total=$((total + 1))
  if grep -q -- "$2" <<<"$out"; then
    echo "    PROOF FAIL: $1 ('$2' is in the output)"
    fails=$((fails + 1))
  else
    echo "    PROOF OK: $1"
  fi
}

echo "== a manifest that is not there, or not a claim"
run_case "no manifest at that path"          35 LANE-MANIFEST-MISSING  --lane checks/fixtures/lane-bar/absent.yml
run_case "a manifest with nothing in it"     30 LANE-MANIFEST-EMPTY    --lane "$cases/empty.yml"
run_case "rows: []"                          30 LANE-MANIFEST-EMPTY    --lane "$cases/rows-empty.yml"
run_case "no rows: key at all"               31 LANE-MANIFEST-MALFORMED --lane "$cases/no-rows.yml"
run_case "a key nothing reads"               31 LANE-MANIFEST-MALFORMED --lane "$cases/unknown-key.yml"
expect "the unknown key is named" 'has key(s) owner'
run_case "an item that is not a row id"      31 LANE-MANIFEST-MALFORMED --lane "$cases/bad-id.yml"
expect "the bad item is named" "item 'a7' is not a row id"

echo
echo "== a claim about rows the plan cannot back"
run_case "a row that is not in the plan"     32 LANE-ROW-UNKNOWN       --lane "$cases/unknown-row.yml"
expect "the unknown row is named" 'row A99 is not in the plan'
run_case "a row declared twice"              33 LANE-ROW-DUPLICATE     --lane "$cases/duplicate.yml"
expect "the duplicate is named" 'row A7 is declared more than once'
run_case "a row the plan declares UNENFORCED" 34 LANE-ROW-UNENFORCED   --lane "$cases/unenforced-declared.yml"
expect "the row and its rule are named" 'row A1 is not enforced: the plan declares it UNENFORCED'
run_case "a row whose check is not landed"   34 LANE-ROW-UNENFORCED    --lane "$cases/not-landed.yml"
expect "the missing check is named" 'not landed in this repository: alert-latency'
run_case "rows that are only symbols"        34 LANE-ROW-UNENFORCED    --lane "$cases/symbol-only.yml"
expect "a symbol is named as a symbol" 'it names `ack_latency_s`, a field, function or symbol rather than a check'
expect "a symbol is named as a symbol (2)" 'it names `clock_offset_ms`, a field, function or symbol rather than a check'

echo
echo "== the real lane this bar was built for"
run_case "the control lane manifest"         0 -    --lane checks/lanes/gsi-boot-test-control.yml
expect "the lane is admitted by name" 'PASS COVERAGE-LANE lane=gsi-boot-test-control admitted'
expect "and it says how many rows" 'rows:     13 declared, all enforced by a landed, invoked check'
refute "A8 is no longer a refusal" 'row A8 is not enforced'
refute "B4 is no longer a refusal" 'row B4 is not enforced'

echo
echo "== the override: narrow, attributable, and loud"
run_case "override with no reason"           37 LANE-OVERRIDE-UNATTRIBUTED --lane "$cases/unenforced-declared.yml" --allow-pre-rules
run_case "override cannot waive an unknown row" 32 LANE-ROW-UNKNOWN --lane "$cases/unknown-row.yml" --allow-pre-rules --allow-pre-rules-reason "waiving anyway"
refute "the unknown row is still refused under override" 'PRE-RULES lane='

total=$((total + 1))
echo "--- override with a reason, on a lane that still has a row to go past"
export GITHUB_STEP_SUMMARY="$work/summary.md"
export GITHUB_ACTOR="proof"
export GITHUB_RUN_ID="0000"
export GITHUB_RUN_ATTEMPT="1"
: > "$GITHUB_STEP_SUMMARY"
out=$( cd "$repo" && python3 checks/coverage.py --lane "$cases/unenforced-declared.yml" \
        --allow-pre-rules --allow-pre-rules-reason "proof: showing the stamped override" 2>&1 )
rc=$?
printf '%s\n' "$out" | sed 's/^/    /'
echo "    -- step summary written by that run:"
sed 's/^/    /' "$GITHUB_STEP_SUMMARY"
if [ "$rc" != 0 ]; then
  echo "    PROOF FAIL: exit $rc, wanted 0"
  fails=$((fails + 1))
elif ! grep -q '^PRE-RULES lane=fixture-unenforced-declared actor=proof run=0000 attempt=1' <<<"$out"; then
  echo "    PROOF FAIL: the run does not say who took it past its rows"
  fails=$((fails + 1))
else
  echo "    PROOF OK: exit 0, PRE-RULES stamped with the actor, the run and the reason"
fi
for row in A1; do
  expect "PRE-RULES names $row" "PRE-RULES row $row is not enforced"
  total=$((total + 1))
  if grep -q "$row" "$GITHUB_STEP_SUMMARY"; then
    echo "    PROOF OK: the step summary names $row"
  else
    echo "    PROOF FAIL: the step summary does not name $row"
    fails=$((fails + 1))
  fi
done
total=$((total + 1))
if grep -q 'PRE-RULES' "$GITHUB_STEP_SUMMARY"; then
  echo "    PROOF OK: the step summary carries the PRE-RULES stamp"
else
  echo "    PROOF FAIL: the step summary has no PRE-RULES stamp"
  fails=$((fails + 1))
fi
unset GITHUB_STEP_SUMMARY GITHUB_ACTOR GITHUB_RUN_ID GITHUB_RUN_ATTEMPT

echo
echo "== the bar cannot be stepped over by a gate that is itself failing"
run_case "a plan the lock never agreed with" 36 LANE-GATE-UNSOUND --lane "$cases/admit.yml" --rules-file "$cases/plan-moved.md"
run_case "the same, with the override set"   36 LANE-GATE-UNSOUND --lane "$cases/admit.yml" --rules-file "$cases/plan-moved.md" --allow-pre-rules --allow-pre-rules-reason "the override does not cover this"
refute "an unsound gate never prints PRE-RULES" 'PRE-RULES lane='

echo
echo "== the two bars are not the same bar"
run_case "--lane with --min-coverage"        20 - --lane "$cases/admit.yml" --min-coverage 100
run_case "--allow-pre-rules with no --lane"  20 - --allow-pre-rules

echo
echo "== the admitted lane, last"
run_case "a lane whose declared rows are all enforced" 0 - --lane "$cases/admit.yml"
expect "the lane is admitted by name" 'PASS COVERAGE-LANE lane=fixture-admit admitted'
expect "and it says how many rows" 'rows:     9 declared, all enforced by a landed, invoked check'

echo
echo "== the global gate is unchanged by any of this"
total=$((total + 1))
echo "--- checks/coverage.py with no arguments"
out=$( cd "$repo" && python3 checks/coverage.py 2>&1 )
rc=$?
printf '%s\n' "$out" | sed 's/^/    /'
# The denominator is the plan's row count, read from the lock rather than written here: the plan
# publishes revisions, and a proof that hard-codes the count fails on a plan edit it has nothing
# to do with, which teaches everyone to update the number instead of reading it.
plan_rows=$(grep -cE '^  [A-Z]+[0-9]+:$' "$repo/checks/rules.lock")
if [ "$rc" = 0 ] && grep -qE "^coverage: [1-9][0-9]*/${plan_rows} rows enforced" <<<"$out" \
   && grep -q '^PASS: ' <<<"$out"; then
  echo "    PROOF OK: exit 0, $(grep -oE 'coverage: [0-9]+/[0-9]+' <<<"$out"), PASS"
else
  echo "    PROOF FAIL: the global gate no longer prints a count over ${plan_rows} rows and PASS at exit 0"
  fails=$((fails + 1))
fi

echo
echo "$((total - fails))/$total checks behaved"
[ "$fails" -eq 0 ]
