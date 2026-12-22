#!/usr/bin/env python3
"""The plan's row ids, derived from RULES.md itself (#69).

    plan_rows.py [--root DIR] [--rules-file PATH] [--json]

Every checklist row is a row of the plan, and the only source for that list is the plan. This
reads RULES.md through checks/coverage.py's own parser - the one that already refuses a table line
it cannot read - so a rule added to the plan cannot be silently absent from the checklist, and a
row id in the checklist that the plan does not carry is caught as invented rather than trusted.
"""
import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import coverage  # noqa: E402  (the plan parser lives there and must stay one implementation)


def plan_rows(root=None, rules_file=None):
    root = Path(root) if root else HERE.parent
    lock_path = root / "checks" / "rules.lock"
    lock = {}
    if lock_path.is_file():
        lock = coverage.parse_yaml(lock_path.read_text(), str(lock_path))
    raw, text, source = coverage.load_source(lock, root, rules_file)
    rows, errors = coverage.parse_plan(text, source)
    return rows, errors, source


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None)
    ap.add_argument("--rules-file", default=None)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    rows, errors, source = plan_rows(a.root, a.rules_file)
    if errors:
        for e in errors:
            print(f"FATAL PLAN-ROWS {e}", file=sys.stderr)
        return 2
    ids = sorted(rows, key=lambda r: (r[0], int(r[1:])))
    if a.json:
        print(json.dumps({"source": source, "rows": ids}, indent=2))
    else:
        for rid in ids:
            print(rid)
    return 0


if __name__ == "__main__":
    sys.exit(main())
