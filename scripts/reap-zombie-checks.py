#!/usr/bin/env python3
"""Close check runs that were abandoned in progress, so a dead lane cannot read as alive.

Check run 156865608199, "live pass (control win-capture-order-feedsize)", sat in_progress from
2026-12-21T14:54:35Z while the run that owned it, 50827258708, had already finished at 15:28:34Z
as a failure. The job that owned the log publisher died, the publisher died with it, and nothing
was left that could ever complete the check run: anyone reading checks saw a pass still running.

The test for abandonment - all of these together, none sufficient alone:

  * the check run is in_progress;
  * no runner was ever assigned (runner_name null or empty);
  * it carries no labels;
  * no step ever ran (zero steps recorded);
  * it is older than the age threshold;
  * the run that owns it has finished, so nothing can still be running inside it.

Where those fields come from: the check run object has no runner_name, no labels and no steps at
all (REST docs, checks/runs). The same number in GET /actions/runs/{id}/jobs carries all three -
job id and check run id are one id, and the job's check_run_url names it. The check runs the
harness creates from inside a step (every "live pass (...)") appear in that same jobs list under
the run that created them, verified on 157032118529 and on 156865608199, so this scan needs no
repository-wide check-run listing - and the REST API does not offer one.

Why the owning run's state is part of the test: a check run created by a script never has a
runner, labels or steps, so the first four conditions are true of a healthy live pass too. At
19:16Z on 2026-12-21, 157032118529 was in_progress with runner_name null, labels [], steps 0 and
its publisher alive and writing. Only the state of the run that owns it separates that from
156865608199. parent_must_be_completed=false turns that one condition off; a healthy live pass
then looks exactly like an abandoned one. The API exposes no content-update time for a check run,
so "when did this last change" cannot be tested here at all.

Every check run closed here is closed as failure, with a body that says it was closed by hand to
record abandonment: it is not a step that finished and it is not a cancellation.

Environment: GH_TOKEN, REPO (owner/name), CHECK_RUN_ID (empty = scan the repository), AGE_MINUTES,
DRY_RUN, PARENT_MUST_BE_COMPLETED. Nothing is closed while DRY_RUN is true, which is the default
in the workflow. With GH_TOKEN empty the reads still work on a public repository, which is how
this file was checked locally; a close without a token fails loudly instead of silently.
"""
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone

API = "https://api.github.com"
STAMP = "%Y-%m-%dT%H:%M:%SZ"
RUNS_PER_PAGE = 100


def parse_time(value):
    """A GitHub timestamp, or None. Never raises on a shape this file does not expect."""
    if not value:
        return None
    try:
        return datetime.strptime(value, STAMP).replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def classify(job, run, now, age_minutes, parent_must_be_completed=True):
    """Decide one job record. Pure: no network, no clock. Returns (selected, reason)."""
    status = (job.get("status") or "").lower()
    if status != "in_progress":
        return False, "status is %s, not in_progress" % (status or "missing")
    runner = (job.get("runner_name") or "").strip()
    if runner:
        return False, "a runner was assigned (%s)" % runner
    labels = job.get("labels") or []
    if labels:
        return False, "it carries labels (%s)" % ", ".join(sorted(str(x) for x in labels))
    steps = job.get("steps") or []
    if steps:
        return False, "%d step(s) ran" % len(steps)
    started = parse_time(job.get("started_at")) or parse_time(run.get("created_at"))
    if started is None:
        return False, "no start time to measure an age from"
    age = (now - started).total_seconds() / 60.0
    if age <= age_minutes:
        return False, "younger than the threshold (%.0f min, threshold %d min)" % (age, age_minutes)
    run_status = (run.get("status") or "").lower()
    if parent_must_be_completed and run_status != "completed":
        return False, "its run %s is still %s" % (run.get("id"), run_status or "unknown")
    return True, "abandoned: no runner, no labels, no steps, %.0f min old, its run %s is %s" % (
        age, run.get("id"), run_status or "unknown")


def api(method, path, token, body=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "reap-zombie-checks",
    }
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(API + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as err:
        detail = err.read().decode("utf-8", "replace")[:400]
        raise SystemExit("%s %s -> HTTP %s: %s" % (method, path, err.code, detail))
    return json.loads(raw) if raw else {}


def describe(check):
    return "status=%s conclusion=%s" % (check.get("status"), check.get("conclusion"))


def closing_body(check, job, run, now):
    name = job.get("name") or check.get("name") or "check run"
    last = ((check.get("output") or {}).get("title") or "").strip()
    if len(last) > 120:
        last = last[:117] + "..."
    started = job.get("started_at") or run.get("created_at") or "unknown"
    summary = "\n".join([
        "This check run was left in_progress after the run that owned it had finished. "
        "Nothing was left that could complete it, so it was closed by hand to record the "
        "abandonment.",
        "",
        "- check run: %s %r" % (check.get("id") or job.get("id"), name),
        "- owning run: %s %r - %s/%s" % (run.get("id"), run.get("name"),
                                         run.get("status"), run.get("conclusion")),
        "- started: %s; closed: %s" % (started, now.strftime(STAMP)),
        "- runner: none was ever assigned. labels: none. steps recorded: 0.",
        "- last content: the API exposes no content-update time for a check run, so the last "
        "moment its publisher wrote to it is not recorded here. Its output still reads: %s"
        % (last or "(empty)"),
        "",
        "Closed by hand by the reap-zombie-checks workflow (workflow_dispatch) to record "
        "abandonment. This is not a step that finished and it is not a cancellation: no step "
        "ran, and none was going to.",
    ])
    return {
        "status": "completed",
        "conclusion": "failure",
        "completed_at": now.strftime(STAMP),
        "output": {"title": "abandoned: %s" % name, "summary": summary},
    }


def close_one(repo, token, check_id, job, run, dry_run, now):
    """Read the check run, close it unless this is a dry run, read it back."""
    before = api("GET", "/repos/%s/check-runs/%s" % (repo, check_id), token)
    print("  before: %s" % describe(before))
    body = closing_body(before, job, run, now)
    if dry_run:
        print("  dry run: would PATCH completed/failure, title %r" % body["output"]["title"])
        return
    api("PATCH", "/repos/%s/check-runs/%s" % (repo, check_id), token, body)
    after = api("GET", "/repos/%s/check-runs/%s" % (repo, check_id), token)
    print("  after:  %s" % describe(after))


def scan(repo, token, age_minutes, dry_run, parent_must_be_completed, now):
    """Every check run the repo's recent runs can own, tested one job at a time."""
    runs = {}
    for path in ("/repos/%s/actions/runs?per_page=%d" % (repo, RUNS_PER_PAGE),
                 "/repos/%s/actions/runs?status=in_progress&per_page=%d" % (repo, RUNS_PER_PAGE)):
        listing = api("GET", path, token)
        for run in listing.get("workflow_runs", []):
            runs[run["id"]] = run
    print("scanning %d workflow runs (%d of them in_progress)"
          % (len(runs), sum(1 for r in runs.values() if r.get("status") == "in_progress")))

    zombies, alive, read, closed = [], 0, 0, 0
    for run_id in sorted(runs, reverse=True):
        run = runs[run_id]
        jobs = api("GET", "/repos/%s/actions/runs/%s/jobs?filter=latest&per_page=100"
                   % (repo, run_id), token).get("jobs", [])
        for job in jobs:
            read += 1
            if (job.get("status") or "").lower() != "in_progress":
                continue
            selected, reason = classify(job, run, now, age_minutes, parent_must_be_completed)
            check_id = str(job.get("id"))
            if not selected:
                alive += 1
                print("alive  %s %r: %s" % (check_id, job.get("name"), reason))
                continue
            zombies.append(check_id)
            print("zombie %s %r: %s" % (check_id, job.get("name"), reason))
            close_one(repo, token, check_id, job, run, dry_run, now)
            closed += 0 if dry_run else 1

    print("")
    print("tally: %d job(s) read, %d in_progress left alone, %d abandoned, %d closed%s"
          % (read, alive, len(zombies), closed,
             " (dry run: nothing was closed)" if dry_run else ""))
    if zombies:
        print("abandoned check runs: %s" % " ".join(zombies))
    return 0


def single(repo, token, check_id, age_minutes, dry_run, parent_must_be_completed, now):
    """One named check run. The caller named it, so the owning run need not have finished."""
    check = api("GET", "/repos/%s/check-runs/%s" % (repo, check_id), token)
    print("named check run %s %r: %s" % (check_id, check.get("name"), describe(check)))
    # The job record carries the runner, the labels and the steps. Its run is found through the
    # check suite: a check run names only its suite, and a workflow run names the same suite id.
    job, run = None, {}
    suite = (check.get("check_suite") or {}).get("id")
    listing = api("GET", "/repos/%s/actions/runs?per_page=%d" % (repo, RUNS_PER_PAGE), token)
    owner = next((r for r in listing.get("workflow_runs", [])
                  if suite and r.get("check_suite_id") == suite), None)
    if owner is not None:
        run = owner
        for j in api("GET", "/repos/%s/actions/runs/%s/jobs?filter=latest&per_page=100"
                     % (repo, owner["id"]), token).get("jobs", []):
            if str(j.get("id")) == str(check_id):
                job = j
                break
    if job is None:
        job = {"id": check_id, "name": check.get("name"), "status": check.get("status"),
               "started_at": check.get("started_at")}
        print("  no job record found for this id; using the check run's own status and start time")
    print("  owning run: %s %r - %s/%s" % (run.get("id"), run.get("name"),
                                           run.get("status"), run.get("conclusion")))
    selected, reason = classify(job, run, now, age_minutes, parent_must_be_completed)
    print("  %s: %s" % ("zombie" if selected else "alive", reason))
    if not selected:
        print("nothing to do")
        return 0
    close_one(repo, token, check_id, job, run, dry_run, now)
    return 0


def env_flag(name, default):
    raw = (os.environ.get(name) or "").strip().lower()
    if not raw:
        return default
    return raw in ("1", "true", "yes", "on")


def main():
    repo = (os.environ.get("REPO") or "").strip()
    if not repo:
        raise SystemExit("REPO is not set (owner/name)")
    token = (os.environ.get("GH_TOKEN") or "").strip()
    check_id = (os.environ.get("CHECK_RUN_ID") or "").strip()
    dry_run = env_flag("DRY_RUN", True)
    parent_must_be_completed = env_flag("PARENT_MUST_BE_COMPLETED", True)
    try:
        age_minutes = int((os.environ.get("AGE_MINUTES") or "30").strip())
    except ValueError:
        raise SystemExit("AGE_MINUTES is not a whole number of minutes")
    now = datetime.now(timezone.utc)

    print("repo %s, dry_run=%s, age_minutes=%d, parent_must_be_completed=%s, token=%s"
          % (repo, dry_run, age_minutes, parent_must_be_completed, "present" if token else "absent"))
    if check_id:
        return single(repo, token, check_id, age_minutes, dry_run, parent_must_be_completed, now)
    return scan(repo, token, age_minutes, dry_run, parent_must_be_completed, now)


if __name__ == "__main__":
    sys.exit(main())
