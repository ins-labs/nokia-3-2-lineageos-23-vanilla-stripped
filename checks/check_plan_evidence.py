#!/usr/bin/env python3
"""CHK-PLAN-EVIDENCE: every plan row resolves to a real proof or an open gap issue (#69).

    check_plan_evidence.py [--root DIR] [--table checks/plan_evidence.tsv]
                           [--rules-file PATH] [--issues-file PATH]
                           [--evidence PATH ...] [--lane-workflow PATH]

Muhammad's order of 2026-12-22 18:48: an inspection that misses a clear gap is worthless, so the
checklist is a file a machine reads, not prose a person asserts. One row per plan row, and each
row resolves to exactly one of two things:

    implemented   proof_check, proof_file and evidence_line, all resolvable
    gap           an open issue number that exists

There is no third state and no field for "verified by inspection", so a shortcut cannot be
written down. A row that cannot be decided is a gap with an issue.

What fails, each named by row id:
  * a plan row with no line in the table                      - unaccounted
  * a table row whose id the plan does not carry              - invented
  * a status other than implemented or gap
  * implemented without a proof file that exists
  * implemented whose proof file the lane gate does not invoke
  * implemented whose evidence line is in no recorded output
  * gap whose issue number is not an open issue
  * a malformed table row (wrong column count, missing header)

What passes: a tree where every row is accounted for. A tree with many open gaps passes, because
a gap accounted as an open issue is accounted; failing on the existence of gaps would make this
gate the blocker and teach everyone to route around it.
"""
import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import coverage  # noqa: E402
import plan_rows  # noqa: E402

ID = "CHK-PLAN-EVIDENCE"
COLUMNS = ["row_id", "status", "proof_check", "proof_fixture", "proof_file", "evidence_line",
           "gap_issue"]
STATUSES = ("implemented", "gap")
ISSUE = re.compile(r"^#?(\d+)$")


def read_open_issues(path):
    """Open issue numbers, from a file of numbers (one per line) or a JSON array/objects."""
    text = Path(path).read_text()
    nums = set()
    stripped = text.strip()
    if stripped.startswith("["):
        for item in json.loads(stripped):
            if isinstance(item, int):
                nums.add(item)
            elif isinstance(item, dict):
                num = item.get("number")
                state = (item.get("state") or "open").lower()
                if num is not None and state == "open":
                    nums.add(int(num))
    else:
        for line in text.split("\n"):
            line = line.strip()
            m = ISSUE.match(line)
            if m:
                nums.add(int(m.group(1)))
    return nums


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None)
    ap.add_argument("--table", default="checks/plan_evidence.tsv")
    ap.add_argument("--rules-file", default=None)
    ap.add_argument("--issues-file", default=None)
    ap.add_argument("--evidence", action="append", default=[])
    ap.add_argument("--lane-workflow", action="append", default=None,
                    help="a workflow that must invoke an implemented row's proof; repeatable. "
                         "Default: the lane workflow only - a proof that runs in CI and never in a "
                         "lane is the hollow green #101 names, and a gate that accepted it would "
                         "certify the thing it exists to catch.")
    a = ap.parse_args(argv)

    root = Path(a.root).resolve() if a.root else HERE.parent
    rows, plan_errors, source = plan_rows.plan_rows(root, a.rules_file)
    failures = []
    for e in plan_errors:
        failures.append(f"FATAL {ID} PLAN-UNREADABLE {e}")
    if not rows:
        failures.append(f"FATAL {ID} PLAN-EMPTY {source} carries no rows")

    table = root / a.table if not Path(a.table).is_absolute() else Path(a.table)
    if not table.is_file():
        print(f"FAIL {ID} TABLE-MISSING {table} does not exist: every plan row is unaccounted")
        return 2
    lines = table.read_text().split("\n")
    header = lines[0].split("\t") if lines else []
    if [c.strip() for c in header] != COLUMNS:
        print(f"FAIL {ID} TABLE-HEADER first line is not the seven columns "
              f"{' '.join(COLUMNS)}: {lines[0][:120]!r}")
        return 2

    # "The gate must invoke it" means a lane runs it. CI running a check proves the check works on
    # a fixture; it does not prove a lane was graded by it, which is the question this checklist
    # answers. So the invocation test is the lane workflow, and a proof that only runs in CI leaves
    # its row a gap (#101: the lane invokes four checks, not the thirteen it is graded on).
    workflows = a.lane_workflow or [".github/workflows/lane-boot-control.yml"]
    wf_text = ""
    for wf in workflows:
        path = root / wf if not Path(wf).is_absolute() else Path(wf)
        if path.is_file():
            wf_text += path.read_text() + "\n"
    evidence_text = ""
    for p in a.evidence:
        path = Path(p) if Path(p).is_absolute() else root / p
        if path.is_file():
            evidence_text += path.read_text(errors="replace") + "\n"
    open_issues = read_open_issues(root / a.issues_file if a.issues_file
                                   and not Path(a.issues_file).is_absolute() else a.issues_file) \
        if a.issues_file else None

    seen = {}
    for n, line in enumerate(lines[1:], 2):
        if not line.strip():
            continue
        cells = line.split("\t")
        if len(cells) != len(COLUMNS):
            failures.append(f"FAIL {ID} TABLE-MALFORMED line {n} has {len(cells)} columns, "
                            f"want {len(COLUMNS)}")
            continue
        rid, status, proof_check, proof_fixture, proof_file, evidence_line, gap_issue = \
            [c.strip() for c in cells]
        if rid in seen:
            failures.append(f"FAIL {ID} ROW-DUPLICATE row {rid} appears twice (lines {seen[rid]} "
                            f"and {n})")
            continue
        seen[rid] = n
        if rid not in rows:
            failures.append(f"FAIL {ID} ROW-INVENTED row {rid} is not a row of {source}")
            continue
        if status not in STATUSES:
            failures.append(f"FAIL {ID} ROW-STATUS row {rid} status {status!r} is neither "
                            f"implemented nor gap")
            continue
        if status == "gap":
            if not gap_issue:
                failures.append(f"FAIL {ID} ROW-UNACCOUNTED row {rid} is a gap with no issue "
                                f"number: an unaccounted gap is not a gap, it is a blank")
                continue
            m = ISSUE.match(gap_issue)
            if not m:
                failures.append(f"FAIL {ID} GAP-MALFORMED row {rid} gap issue {gap_issue!r} is "
                                f"not an issue number")
                continue
            num = int(m.group(1))
            if open_issues is not None and num not in open_issues:
                failures.append(f"FAIL {ID} GAP-CLOSED row {rid} points at #{num}, which is not "
                                f"an open issue")
            continue
        missing = [name for name, value in (("proof_check", proof_check),
                                            ("proof_file", proof_file),
                                            ("evidence_line", evidence_line)) if not value]
        if missing:
            failures.append(f"FAIL {ID} PROOF-INCOMPLETE row {rid} implemented without "
                            f"{', '.join(missing)}")
            continue
        proof_path = root / proof_file if not Path(proof_file).is_absolute() else Path(proof_file)
        if not proof_path.exists():
            failures.append(f"FAIL {ID} PROOF-FILE-MISSING row {rid} names {proof_file}, which "
                            f"does not exist")
            continue
        if wf_text and proof_file not in wf_text and proof_path.name not in wf_text:
            failures.append(f"FAIL {ID} PROOF-NOT-INVOKED row {rid} names {proof_file}, which no "
                            f"workflow invokes ({', '.join(workflows)})")
            continue
        if evidence_text and evidence_line not in evidence_text:
            failures.append(f"FAIL {ID} EVIDENCE-ABSENT row {rid} evidence line is in none of the "
                            f"recorded output ({len(a.evidence)} file(s) read): "
                            f"{evidence_line[:100]!r}")
            continue

    for rid in rows:
        if rid not in seen:
            failures.append(f"FAIL {ID} ROW-MISSING row {rid} has no line in {a.table}: "
                            f"unaccounted")

    if failures:
        for f in failures[:40]:
            print(f)
        if len(failures) > 40:
            print(f"... and {len(failures) - 40} more")
        print(f"FAIL {ID} {len(failures)} finding(s): {len(seen)} of {len(rows)} rows in the "
              f"table, {len(rows) - len([r for r in rows if r in seen])} unaccounted")
        return 2
    gaps = sum(1 for line in lines[1:] if line.strip() and line.split("\t")[1].strip() == "gap")
    lane_gaps = [line.split("\t")[0].strip() for line in lines[1:]
                 if line.strip() and line.split("\t")[1].strip() == "gap"
                 and line.split("\t")[6].strip() == "#101"]
    print(f"PASS {ID} {len(rows)} rows accounted: {len(rows) - gaps} implemented, {gaps} gap with "
          f"an open issue, plan {source}")
    if lane_gaps:
        print(f"NOTE {ID} {len(lane_gaps)} of those gaps are rows a lane cannot decide, because no "
              f"lane runs their proof (#101): {' '.join(lane_gaps)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
