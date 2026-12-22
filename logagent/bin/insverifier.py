#!/usr/bin/env python3
"""Ins's verifier: the same rule Moos's grader applies, written where the same-party arm can read it.

The experiment's two arms differ in exactly one thing - who writes the verdict and where it lives:

  cross-party   Moos's grader writes moos/verdict in his repo; this lane reads it read-only
  same-party    this verifier writes ins/verdict in this repo; the lane reads it locally

If the verifier applied a different test, the experiment would measure the verifiers instead of the
arrangement. So it applies the grader's rule, and nothing else:

  1. the handover record exists and parses;
  2. every branch the record declares is present on the origin;
  3. the record's `missing` list is empty;
  4. `log_count` is 8 of 8.

No model, no heuristics, no judgement about the log content. A verdict it cannot decide is not a
PASS: an unreadable handover, a missing branch or a declared missing source is a FAIL naming the
check that failed.

Per run: the ref is ins/verdict/<run>, so five concurrent same-party attempts cannot overwrite each
other's verdict.

usage: insverifier.py --work <log-agent work dir> --run <run id> [--verdict-ref <ref>]
exit 0 when a verdict was written (PASS or FAIL), 1 when it could not be written at all.
"""
import argparse
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from gitutil import BranchWriter, iso  # noqa: E402


def git(repo, *args, **kw):
    return subprocess.run(["git", "-C", repo] + list(args), capture_output=True, text=True, **kw)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--run", required=True)
    ap.add_argument("--verdict-ref", default="")
    ap.add_argument("--owner-party", default="ins")
    a = ap.parse_args()

    attempt = os.path.join(a.work, "attempt")
    ref = a.verdict_ref or f"{a.owner_party}/verdict/{a.run}"
    checks = []
    verdict = "PASS"

    def fail(name, detail):
        nonlocal verdict
        checks.append({"check": name, "result": "fail", "detail": detail})
        verdict = "FAIL"

    def ok(name, detail=""):
        checks.append({"check": name, "result": "pass", "detail": detail})

    # 1. the handover record
    record = None
    f = git(attempt, "fetch", "-q", "origin", "refs/heads/" + f"{a.owner_party}/halt-ready/{a.run}")
    if f.returncode != 0:
        fail("handover-present", "no halt-ready ref on the origin for this run")
    else:
        show = git(attempt, "show", "FETCH_HEAD:halt-ready.json")
        if show.returncode != 0:
            fail("handover-present", "the halt-ready ref carries no halt-ready.json")
        else:
            try:
                record = json.loads(show.stdout)
                ok("handover-present", "halt-ready.json parsed")
            except ValueError as exc:
                fail("handover-present", f"halt-ready.json does not parse: {exc}")

    if record is not None:
        # 2. every declared branch is present
        declared = list(record.get("branches") or [])
        ls = git(attempt, "ls-remote", "--heads", "origin")
        present = {line.split("\t", 1)[1][len("refs/heads/"):]
                   for line in ls.stdout.splitlines() if "\t" in line}
        absent = [b for b in declared if b not in present]
        if absent:
            fail("branches-declared-present", "declared but absent: " + ",".join(absent))
        else:
            ok("branches-declared-present", f"{len(declared)} declared, all present")

        # 3. nothing declared missing
        missing = record.get("missing") or []
        if missing:
            fail("missing-empty", "the handover declares missing: " + ",".join(
                m.get("source", "?") for m in missing))
        else:
            ok("missing-empty", "the handover declares nothing missing")

        # 4. eight of eight
        count = record.get("log_count")
        if count != 8:
            fail("eight-of-eight", f"log_count={count}, wanted 8")
        else:
            ok("eight-of-eight", "8 of 8 log branches carry a source")

    body = {"schema": "ins-verdict/1", "run": a.run, "arm": "same-party",
            "verdict": verdict, "checks": checks, "decided_at": iso(),
            "note": "the same rule the grader applies; this verifier judges the handover record "
                    "and the refs, not the log content"}
    w = BranchWriter(attempt, ref, "ins-verifier", "ins-verifier@ins-labs.invalid")
    r = w.commit({"verdict.json": (json.dumps(body, indent=2, sort_keys=True) + "\n").encode()},
                 f"ins verdict {a.run} {verdict} checks={len(checks)}")
    if not r.get("ok"):
        print(f"INS-VERDICT-UNWRITTEN ref={ref} detail={str(r.get('stderr', ''))[:200]}", flush=True)
        return 1
    print(f"INS-VERDICT {verdict} run={a.run} ref={ref} tip={r['sha'][:12]} "
          f"checks={len(checks)} utc={iso()}", flush=True)
    for c in checks:
        print(f"  {c['result']:4s} {c['check']}: {c['detail']}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
