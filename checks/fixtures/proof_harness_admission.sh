#!/usr/bin/env bash
# checks/fixtures/proof_harness_admission.sh - make the harness's per-variant admission refuse,
# one class at a time, then admit a variant, and show that no boot work follows a refusal.
#
# The order matters. A refusal is only worth anything if the job behind it does not run, so every
# case below creates the boot marker for a variant only when the admission admitted it, and a
# refused variant has no marker. The refusals come first and the admitted variant last, because a
# bar that only ever refuses is as useless as one that only ever passes.
#
# The manifests are fixtures under checks/fixtures/harness-admission/lanes, read where they sit.
# Nothing in the repo is touched.
#
#   usage: checks/fixtures/proof_harness_admission.sh
#   exit:  0 when every case behaved, 1 when one did not, 2 when the gate is not sound to admit on
set -uo pipefail

here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
lanes="$here/harness-admission/lanes"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

fails=0
total=0
out=""

# Every case is a lane refusal, and a lane refusal is meaningless while the gate itself has
# findings: coverage.py answers 36 in that state by design. Say what is missing instead of
# printing a wall of 36s.
echo "== the gate this bar admits on"
out=$( cd "$repo" && python3 checks/coverage.py 2>&1 )
rc=$?
printf '%s\n' "$out" | grep -E 'coverage:|^FATAL|^PASS' | sed 's/^/    /'
if [ "$rc" != 0 ]; then
  echo "    PROOF BLOCKED (prerequisite, not a verdict): the gate is not sound (exit $rc), so"
  echo "    nothing below can be judged. A DRIFT on CHK-LANE-BAR means checks/rules.lock has not"
  echo "    been re-agreed with the gaps: support in checks/coverage.py; re-agree it with"
  echo "    checks/coverage.py --update-lock, then run this proof again."
  exit 2
fi
echo "    PROOF OK: gate sound, $(sed -n 's/^ *coverage: \([0-9]*\/[0-9]*\) rows.*/\1/p' <<<"$out"), nothing to admit on but these rows"

booted() { # variant rc
  if [ "$2" -eq 0 ]; then : > "$work/boot-$1"; fi
  if [ "$2" -ne 0 ] && [ -e "$work/boot-$1" ]; then
    echo "    PROOF FAIL: boot work for $1 ran after a refusal"
    fails=$((fails + 1))
    return 1
  fi
  return 0
}

run_variant() { # label want_rc want_code variant
  local label=$1 want_rc=$2 want_code=$3 variant=$4
  total=$((total + 1))
  echo "--- $label"
  out=$( cd "$repo" && env -u ALLOW_PRE_RULES -u ALLOW_PRE_RULES_REASON \
           bash checks/admit_variants.sh --lanes-dir "$lanes" "$variant" 2>&1 )
  rc=$?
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
  if booted "$variant" "$rc"; then
    if [ "$want_code" = "-" ]; then
      echo "    PROOF OK: exit $rc admitted, and it is the variant that reaches boot work"
    else
      echo "    PROOF OK: exit $rc $want_code, and no boot work for $variant"
    fi
  fi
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

echo
echo "== a variant with no manifest of its own is refused, not covered by a neighbour's"
run_variant "no manifest for this variant"   35 LANE-MANIFEST-MISSING absent
expect "the missing manifest is named"  'harness-absent.yml does not exist'
expect "the variant is named as the refused one" 'FAIL ADMISSION variant=absent'
expect "and it says boot does not follow" 'the boot job for this variant does not run'

echo
echo "== a manifest that is not a claim"
run_variant "a manifest that is only a comment" 30 LANE-MANIFEST-EMPTY blank
run_variant "rows: []"                       30 LANE-MANIFEST-EMPTY    empty
run_variant "a key nothing reads"            31 LANE-MANIFEST-MALFORMED malformed
expect "the unknown key is named" 'has key(s) owner'
run_variant "a gaps: item that names no step" 31 LANE-MANIFEST-MALFORMED gap-malformed
expect "the empty gap item is named" 'gaps:'
run_variant "a row declared twice"           33 LANE-ROW-DUPLICATE     duplicate
expect "the duplicate is named" 'row A7 is declared more than once'
run_variant "a row that is not in the plan"  32 LANE-ROW-UNKNOWN       unknown-row
expect "the unknown row is named" 'row A99 is not in the plan'

echo
echo "== a step the plan has no row for: the gap, named, and not waivable"
run_variant "a declared gap"                 38 LANE-STEP-GAP          gapped
expect "the gap is named" 'declares a step whose plan row is missing'
expect "the missing row is described" "binds the pass's exit to a verdict"

total=$((total + 1))
echo "--- a declared gap, with the override set and a reason"
out=$( cd "$repo" && ALLOW_PRE_RULES=on ALLOW_PRE_RULES_REASON="proof: trying to waive a gap" \
        bash checks/admit_variants.sh --lanes-dir "$lanes" gapped 2>&1 )
rc=$?
printf '%s\n' "$out" | sed 's/^/    /'
if [ "$rc" = 38 ] && grep -q 'FATAL COVERAGE-LANE LANE-STEP-GAP' <<<"$out" \
   && ! grep -q '^PRE-RULES lane=' <<<"$out"; then
  echo "    PROOF OK: exit 38, the override cannot waive a gap and never stamps PRE-RULES"
else
  echo "    PROOF FAIL: a gap was taken past with an override"
  fails=$((fails + 1))
fi
booted gapped "$rc"

echo
echo "== a row that is written down and not enforced: refused, then taken past by a signed override"
run_variant "a row with no landed check"     34 LANE-ROW-UNENFORCED    unenforced
expect "the row and its rule are named" 'row B8 is not enforced'
expect "the reason names the missing check" 'not landed in this repository: latency-tier'

total=$((total + 1))
echo "--- the same variant, override on, no reason"
out=$( cd "$repo" && ALLOW_PRE_RULES=on env -u ALLOW_PRE_RULES_REASON \
        bash checks/admit_variants.sh --lanes-dir "$lanes" unenforced 2>&1 )
rc=$?
printf '%s\n' "$out" | sed 's/^/    /'
if [ "$rc" = 37 ] && grep -q 'FATAL ADMISSION NO-REASON' <<<"$out"; then
  echo "    PROOF OK: exit 37, an override nobody signed admits nothing"
else
  echo "    PROOF FAIL: exit $rc, wanted 37 with FATAL ADMISSION NO-REASON"
  fails=$((fails + 1))
fi
booted unenforced "$rc"

total=$((total + 1))
echo "--- the same variant, override on, with a reason"
export GITHUB_STEP_SUMMARY="$work/summary.md"
export GITHUB_ACTOR="proof"
export GITHUB_RUN_ID="0000"
export GITHUB_RUN_ATTEMPT="1"
: > "$GITHUB_STEP_SUMMARY"
out=$( cd "$repo" && ALLOW_PRE_RULES=on ALLOW_PRE_RULES_REASON="proof: showing the stamped override" \
        bash checks/admit_variants.sh --lanes-dir "$lanes" unenforced 2>&1 )
rc=$?
printf '%s\n' "$out" | sed 's/^/    /'
echo "    -- step summary written by that run:"
sed 's/^/    /' "$GITHUB_STEP_SUMMARY"
if [ "$rc" = 0 ] \
   && grep -q '^PRE-RULES lane=harness-unenforced actor=proof run=0000 attempt=1' <<<"$out" \
   && grep -q 'allow_pre_rules=on' <<<"$out" \
   && grep -q "^ADMISSION override-read variant=unenforced ALLOW_PRE_RULES=on ALLOW_PRE_RULES_REASON=proof: showing the stamped override" <<<"$out" \
   && grep -q 'PASS ADMISSION variant=unenforced' <<<"$out"; then
  echo "    PROOF OK: exit 0, PRE-RULES stamped with the actor, the run, the reason and the flag value"
  echo "    PROOF OK: the run's log carries the two values it read, by variable name"
  booted unenforced "$rc"
else
  echo "    PROOF FAIL: the signed override did not admit the variant"
  fails=$((fails + 1))
fi
unset GITHUB_STEP_SUMMARY GITHUB_ACTOR GITHUB_RUN_ID GITHUB_RUN_ATTEMPT

echo
echo "== a variant whose rows are all enforced, admitted with no override at all"
run_variant "every declared row enforced"    0  -                      admitted
expect "the variant is admitted by name" 'PASS ADMISSION variant=admitted'
expect "the manifest is named" 'harness-admitted.yml'
expect "an empty gaps: list is a claim, not silence" 'gaps:     none declared'
total=$((total + 1))
if [ -e "$work/boot-admitted" ]; then
  echo "    PROOF OK: the admitted variant is the one that reaches boot work"
else
  echo "    PROOF FAIL: the admitted variant did not reach boot work"
  fails=$((fails + 1))
fi

echo
echo "== a variant name that is not a name cannot name a manifest"
total=$((total + 1))
out=$( cd "$repo" && bash checks/admit_variants.sh --lanes-dir "$lanes" '../etc/passwd' 2>&1 )
rc=$?
printf '%s\n' "$out" | sed 's/^/    /'
if [ "$rc" = 2 ] && grep -q 'FATAL ADMISSION BAD-VARIANT' <<<"$out"; then
  echo "    PROOF OK: exit 2, a path is not a variant"
else
  echo "    PROOF FAIL: exit $rc, wanted 2 with FATAL ADMISSION BAD-VARIANT"
  fails=$((fails + 1))
fi

total=$((total + 1))
echo "--- admission with no variant named"
out=$( cd "$repo" && bash checks/admit_variants.sh 2>&1 )
rc=$?
printf '%s\n' "$out" | sed 's/^/    /'
if [ "$rc" = 2 ] && grep -q 'FATAL ADMISSION no variant named' <<<"$out"; then
  echo "    PROOF OK: exit 2, admission of nothing is not a pass"
else
  echo "    PROOF FAIL: exit $rc, wanted 2"
  fails=$((fails + 1))
fi

echo
echo "== the two variants this repo actually boots"
total=$((total + 1))
echo "--- variant control, on its own manifest"
out=$( cd "$repo" && bash checks/admit_variants.sh control 2>&1 )
rc=$?
printf '%s\n' "$out" | sed 's/^/    /'
if [ "$rc" = 38 ] && grep -q 'FAIL ADMISSION variant=control' <<<"$out"; then
  echo "    PROOF OK: exit 38, the control variant is refused by name"
else
  echo "    PROOF FAIL: exit $rc, wanted 38 with FAIL ADMISSION variant=control"
  fails=$((fails + 1))
fi
# A11 landed on 2026-12-22 (CHK-HARNESS-PIN), so this variant is no longer refused on a row:
# every row it declares is enforced, and what refuses it is the declared gap. A row named here
# again would mean one of them had been unlanded.
total=$((total + 1))
if grep -q 'row [A-Z0-9]* is not enforced' <<<"$out"; then
  echo "    PROOF FAIL: the refusal names an unenforced row; every row this manifest declares is"
  echo "    enforced today, so the refusal should be the declared gap only"
  fails=$((fails + 1))
else
  echo "    PROOF OK: no row is unenforced; the refusal is the gap"
fi
expect "the refusal names the declared gap" 'LANE-STEP-GAP'

total=$((total + 1))
echo "--- variant candidate, on its own manifest"
out=$( cd "$repo" && bash checks/admit_variants.sh candidate 2>&1 )
rc=$?
printf '%s\n' "$out" | sed 's/^/    /'
if [ "$rc" = 38 ] && grep -q 'FAIL ADMISSION variant=candidate' <<<"$out"; then
  echo "    PROOF OK: exit 38, the candidate variant is refused by name"
else
  echo "    PROOF FAIL: exit $rc, wanted 38 with FAIL ADMISSION variant=candidate"
  fails=$((fails + 1))
fi
expect "the candidate's own gap is named" 'artefact booted to the strip'
expect "and it is the candidate that has it" 'lane harness-candidate declares a step whose plan row is missing'

echo
echo "== the wiring: admission is a job of its own, one leg per variant, before boot"
wire() { # description pattern
  total=$((total + 1))
  if grep -q -- "$2" "$repo/.github/workflows/harness.yml"; then
    echo "    PROOF OK: $1"
  else
    echo "    PROOF FAIL: $1 (no '$2' in harness.yml)"
    fails=$((fails + 1))
  fi
}
wire "boot waits for admission"          'needs: \[strip, plan, admission\]'
wire "admission runs on the plan's own variant list" 'variant: \${{ fromJSON(needs.plan.outputs.variants) }}'
wire "admission runs the per-variant bar" 'bash checks/admit_variants.sh "\${{ matrix.variant }}"'
wire "a strip-only dispatch boots nothing, so it admits nothing" "if: inputs.stage != 'strip'"
wire "the override is a repository variable, not a dispatch input" 'ALLOW_PRE_RULES: \${{ vars.HARNESS_ALLOW_PRE_RULES }}'
total=$((total + 1))
# GitHub refuses a workflow file outright when workflow_dispatch declares more than 25 inputs: run
# 51031152162 was rejected at L1 with "you may only define up to 25 `inputs`" and created zero jobs.
# So the count is a ceiling as well as a number, and the log agent's switch is a repository variable
# (vars.HARNESS_LOGAGENT), not a 26th input.
inputs=$(grep -c '^      [a-z_0-9]*:$' <(sed -n '/workflow_dispatch:/,/^# contents:/p' "$repo/.github/workflows/harness.yml"))
if [ "$inputs" = 25 ]; then
  echo "    PROOF OK: workflow_dispatch declares 25 inputs, which is both the count the bar knows and GitHub's ceiling"
elif [ "$inputs" -lt 25 ] 2>/dev/null; then
  echo "    PROOF FAIL: the dispatch input count moved down to $inputs, so an input was removed without this proof being told"
  fails=$((fails + 1))
else
  echo "    PROOF FAIL: workflow_dispatch declares $inputs inputs; GitHub allows 25 and rejects the whole file above that"
  fails=$((fails + 1))
fi
total=$((total + 1))
if grep -q 'logagent:' <(sed -n '/workflow_dispatch:/,/^# contents:/p' "$repo/.github/workflows/harness.yml"); then
  echo "    PROOF FAIL: the log agent's switch is a dispatch input again; it is vars.HARNESS_LOGAGENT"
  fails=$((fails + 1))
else
  echo "    PROOF OK: the log agent's switch is a repository variable, so it costs no dispatch input"
fi

echo
echo "== the lane bar's other lanes are untouched by any of this"
total=$((total + 1))
echo "--- checks/lanes/gsi-boot-test-control.yml"
out=$( cd "$repo" && python3 checks/coverage.py --lane checks/lanes/gsi-boot-test-control.yml 2>&1 )
rc=$?
printf '%s\n' "$out" | grep -E 'FATAL|FAIL|PASS' | sed 's/^/    /'
if [ "$rc" = 0 ] && grep -q 'PASS COVERAGE-LANE lane=gsi-boot-test-control admitted' <<<"$out"; then
  echo "    PROOF OK: the control lane is admitted, and nothing in this change touched it"
else
  echo "    PROOF FAIL: the control lane is no longer admitted (exit $rc)"
  fails=$((fails + 1))
fi

echo
echo "$((total - fails))/$total checks behaved"
[ "$fails" -eq 0 ]
