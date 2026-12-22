#!/bin/sh
# checks/fixtures/proof_plan_evidence.sh - the checklist gate bites on every failure path (#69).
#
#   sh checks/fixtures/proof_plan_evidence.sh
#
# A gate that only ever runs on a good tree is a row that reads green on a fixture of itself. Each
# case below is a small tree built here, run through checks/check_plan_evidence.py, and required to
# fail with the finding named - plus one fully-accounted tree that must pass, including a tree whose
# gaps are all open issues, because accounting for gaps is what the gate asks for.
set -u
HERE=$(cd "$(dirname "$0")/.." && pwd)          # checks/
REPO=$(cd "$HERE/.." && pwd)
GATE="$HERE/check_plan_evidence.py"
W=${W:-/tmp/gsi-plan-evidence-proof}
rm -rf "$W"; mkdir -p "$W"
F=0
ok()  { echo "  CASE OK: $1"; }
bad() { echo "  CASE FAIL: $1"; F=1; }

mk_tree() {   # mk_tree <dir> <table-body-file> [workflow-body-file]
    d="$1"; mkdir -p "$d/checks" "$d/.github/workflows"
    cat > "$d/RULES.md" <<'PLAN'
# the plan

## A. boot

| # | Rule | Enforcement |
|---|---|---|
| A1 | the device boots | check: `checks/check_boot.py` |
| A2 | the log stream is live | UNENFORCED |
PLAN
    printf '#!/bin/sh\nexit 0\n' > "$d/checks/check_boot.py"
    printf 'recorded: PASS CHK-BOOT the device booted\n' > "$d/evidence.txt"
    printf '58\n59\n' > "$d/open-issues.txt"
    if [ -n "${3:-}" ]; then cat "$3" > "$d/.github/workflows/lane-boot-control.yml"
    else printf 'run: checks/check_boot.py\n' > "$d/.github/workflows/lane-boot-control.yml"; fi
    cat > "$d/checks/plan_evidence.tsv" <<'HDR'
row_id	status	proof_check	proof_fixture	proof_file	evidence_line	gap_issue
HDR
    cat "$2" >> "$d/checks/plan_evidence.tsv"
}

run_case() {   # run_case <name> <expect> <grep> <dir>
    out=$(python3 "$GATE" --root "$4" --rules-file RULES.md --issues-file open-issues.txt \
          --evidence evidence.txt 2>&1); rc=$?
    echo "    $(echo "$out" | head -2 | tr '\n' ' ' | cut -c1-150)"
    if [ "$rc" -eq "$2" ] && echo "$out" | grep -q "$3"; then
        ok "$1"
    else
        bad "$1 (exit=$rc, wanted $2 naming $3)"
    fi
}

IMPL='A1	implemented	CHK-BOOT	proof_boot.sh	checks/check_boot.py	PASS CHK-BOOT the device booted	'
GAP='A2	gap	-	-	-	-	58'
BOTH=$(printf '%s\n%s\n' "$IMPL" "$GAP")

echo "=== 1. every row accounted: one implemented, one gap with an open issue -> PASS"
printf '%s\n' "$BOTH" > "$W/t1"; mk_tree "$W/d1" "$W/t1"
run_case "an accounted tree passes, gaps included" 0 "PASS CHK-PLAN-EVIDENCE" "$W/d1"

echo "=== 2. a plan row with no line: unaccounted, named by row id"
printf '%s\n' "$IMPL" > "$W/t2"; mk_tree "$W/d2" "$W/t2"
run_case "a missing row fails as unaccounted" 2 "ROW-MISSING row A2" "$W/d2"

echo "=== 3. a row the plan does not carry: invented"
printf '%s\n%s\nA9\tgap\t-\t-\t-\t-\t59\n' "$IMPL" "$GAP" > "$W/t3"; mk_tree "$W/d3" "$W/t3"
run_case "an invented row id fails" 2 "ROW-INVENTED row A9" "$W/d3"

echo "=== 4. a status that is neither implemented nor gap"
printf '%s\nA2\tverified-by-inspection\t-\t-\t-\t-\t-\n' "$IMPL" > "$W/t4"; mk_tree "$W/d4" "$W/t4"
run_case "status-only inspection has no representation" 2 "ROW-STATUS row A2" "$W/d4"

echo "=== 5. implemented with a proof file that does not exist"
printf 'A1\timplemented\tCHK-BOOT\tproof_boot.sh\tchecks/check_ghost.py\tPASS CHK-BOOT the device booted\t\n%s\n' "$GAP" > "$W/t5"; mk_tree "$W/d5" "$W/t5"
run_case "a nonexistent proof file fails" 2 "PROOF-FILE-MISSING row A1" "$W/d5"

echo "=== 6. implemented with an evidence line that is in no recorded output"
printf 'A1\timplemented\tCHK-BOOT\tproof_boot.sh\tchecks/check_boot.py\tPASS CHK-BOOT something nobody recorded\t\n%s\n' "$GAP" > "$W/t6"; mk_tree "$W/d6" "$W/t6"
run_case "an evidence line absent from the output fails" 2 "EVIDENCE-ABSENT row A1" "$W/d6"

echo "=== 7. implemented whose proof the lane gate does not invoke"
printf 'run: checks/something_else.py\n' > "$W/wf7"; mk_tree "$W/d7" "$W/t1" "$W/wf7"
run_case "a proof the gate never invokes fails" 2 "PROOF-NOT-INVOKED row A1" "$W/d7"

echo "=== 8. a gap pointing at an issue that is not open"
printf '%s\nA2\tgap\t-\t-\t-\t-\t99\n' "$IMPL" > "$W/t8"; mk_tree "$W/d8" "$W/t8"
run_case "a closed or nonexistent issue fails" 2 "GAP-CLOSED row A2" "$W/d8"

echo "=== 9. the generator reads the plan, not the table"
n=$(python3 "$HERE/plan_rows.py" | wc -l | tr -d ' ')
if [ "$n" -eq 83 ]; then ok "plan_rows.py derives 83 rows from RULES.md"
else bad "plan_rows.py derived $n rows, wanted 83"; fi
if python3 "$HERE/plan_rows.py" | grep -qx "E15"; then ok "E15 (the unenforced row) is in the derived set"
else bad "the derived set is missing E15"; fi

echo "---"
if [ "$F" -eq 0 ]; then echo "PROOF OK: the gate passes an accounted tree and fails, by row id, on every unaccounted or unresolvable one"; else echo "PROOF FAILED"; fi
exit "$F"
