#!/usr/bin/env python3
"""The reaper's selection, against canned two-read evidence, and against an empty one.

The rule the owner settled on is time-based, not shape-based: a job whose publisher died keeps its
runner, its labels and its steps, so only "past the budget its own log states" plus "the log did not
move while the reaper watched" separates a dead publisher from a slow one. Every case here is a real
shape from moos-labs/gsi-boot-test, with the clock fixed.

The case that matters most is b: past its budget and still writing. A reaper that closes it marks a
live lane failed, which is worse than the dead-lane-reads-as-alive defect it is meant to fix. The
last check runs the same cases against an empty implementation and requires them to fail.
"""
import importlib.util
import json
import pathlib
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
IMPL = ROOT / "scripts" / "reap-zombie-checks.py"
WORKFLOW = ROOT / ".github" / "workflows" / "reap-zombie-checks.yml"
FIXTURES = HERE / "fixtures" / "jobs.json"


def load_module(path, name="reaper_under_test"):
    spec = importlib.util.spec_from_file_location(name, str(path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_cases(module, fixtures, verbose=True):
    failures = []
    for case in fixtures["cases"]:
        now = module.parse_time(case["now"])
        selected, reason = module.classify(case["job"], case["run"], case["read_a"],
                                           case["read_b"], now)
        ok = selected == case["selected"]
        if ok and case.get("reason_contains") and case["reason_contains"] not in reason:
            ok = False
        if verbose:
            print("%s %s" % ("ok  " if ok else "FAIL", case["name"]))
            print("       selected=%s reason=%s" % (selected, reason))
        if not ok:
            failures.append("%s: wanted selected=%s (%r), got selected=%s (%r)"
                            % (case["name"], case["selected"], case.get("reason_contains"),
                               selected, reason))
    return failures


def workflow_checks():
    """String checks on the workflow file: what may trigger it, and what it may write."""
    if not WORKFLOW.exists():
        return ["%s does not exist" % WORKFLOW]
    text = WORKFLOW.read_text()
    failures = []
    for needle, why in [("workflow_dispatch:", "the only trigger"),
                        ("checks: write", "the permission the PATCH needs"),
                        ("scripts/reap-zombie-checks.py", "the script it runs"),
                        ("dry_run:", "the input that makes the first dispatch harmless"),
                        ("check_run_id:", "single-run mode"),
                        ("wait_seconds:", "the wait between read A and read B")]:
        if needle not in text:
            failures.append("workflow is missing %r (%s)" % (needle, why))
    for banned, why in [("schedule:", "no schedule"), ("  push:", "no push trigger"),
                        ("  pull_request:", "no pull_request trigger"),
                        ("pull_request_target", "never pull_request_target"),
                        ("contents: write", "nothing may write the repository"),
                        ("actions: write", "nothing may write actions")]:
        if banned in text:
            failures.append("workflow contains %r (%s)" % (banned, why))
    if "default: true" not in text:
        failures.append("dry_run does not default to true: the first dispatch could close runs")
    return failures


def main():
    fixtures = json.loads(FIXTURES.read_text())
    print("== the selection, %d cases" % len(fixtures["cases"]))
    failures = run_cases(load_module(IMPL), fixtures)

    print("")
    print("== the same cases against an empty implementation")
    empty = pathlib.Path(tempfile.mkdtemp()) / "empty_reaper.py"
    empty.write_text("def parse_time(value):\n    return None\n\n\n"
                     "def classify(job, run, read_a, read_b, now):\n"
                     "    return False, \"empty implementation\"\n")
    empty_failures = run_cases(load_module(empty, "empty_reaper"), fixtures, verbose=False)
    wanted = sum(1 for c in fixtures["cases"] if c["selected"])
    print("empty implementation failed %d of %d cases, %d of them expect selection"
          % (len(empty_failures), len(fixtures["cases"]), wanted))
    if len(empty_failures) < wanted:
        failures.append("an empty implementation passes %d case(s) that expect selection"
                        % (wanted - len(empty_failures)))

    print("")
    print("== the workflow file")
    workflow_failures = workflow_checks()
    for f in workflow_failures:
        print("FAIL %s" % f)
    if not workflow_failures:
        print("ok   workflow_dispatch only, checks: write and no repository write, dry_run default")
    failures += workflow_failures

    print("")
    if failures:
        print("FAILED")
        for f in failures:
            print(" - %s" % f)
        return 1
    print("all %d cases and the workflow checks pass" % len(fixtures["cases"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
