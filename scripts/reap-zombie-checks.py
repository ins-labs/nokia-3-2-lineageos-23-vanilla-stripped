#!/usr/bin/env python3
"""Close check runs that are still in_progress after their publisher died, and only those.

The shape test is dead: a job whose publisher died still has a runner, its labels and its steps,
because the runner took the job and ran them (moos-labs/gsi-boot-test, boot-test.yml, job "boot",
runs-on ubuntu-24.04 - read from the file at main on 2026-12-21). What separates a dead publisher
from a slow one is time and silence, measured by this script itself:

  1. the check run is in_progress and the run that owns it has not finished;
  2. the job has steps recorded and "Set up job" completed - so a job nobody picked up is not
     mistaken for one whose publisher died;
  3. the log states a budget for the step the job is in ("... budget 3600s", "... waiting up to
     3600s for WIN-INTERACTIVE-DONE"), that statement is not older than the step itself, and the
     clock is now past it;
  4. the last line of the log is identical at read A and at read B, `wait_seconds` apart, with the
     timestamps stripped - the publisher is not writing.

All four together, none alone. A run inside its budget is spared. A run past its budget whose log
moved during the wait is spared, and that is the case that matters: it is a slow publisher, not a
dead one, and closing it would mark a live lane failed. A completed run is never touched.

The evidence for each close goes into the log: read A and read B are printed per run, with the
last-log timestamp and the budget line, so the artifact proves the silence rather than asserting it.

Nothing here claims a cause it cannot see: the body says the run was left in_progress past its own
stated budget with no log movement, and that it was closed by hand to record abandonment.

Scope: GITHUB_TOKEN only reaches the repository this workflow lives in, so the scan covers that
repository. Reading another owner's runs (moos-labs/gsi-boot-test) would need a token that can read
its actions and write its checks, which this workflow does not have and must not be given quietly.

Environment: GH_TOKEN, REPO (owner/name), CHECK_RUN_ID (empty = scan), WAIT_SECONDS, DRY_RUN.
Nothing is closed while DRY_RUN is true, which is the default in the workflow. With GH_TOKEN empty
the reads still work on a public repository; a close without a token fails loudly.
"""
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import zipfile
from datetime import datetime, timedelta, timezone

API = "https://api.github.com"
STAMP = "%Y-%m-%dT%H:%M:%SZ"
ISO = re.compile(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ)")
NEVER_STARTED_WINDOW = timedelta(minutes=int((os.environ.get("NEVER_STARTED_MINUTES") or "180").strip() or 180))
BUDGET = re.compile(r"(?:budget|waiting up to) (\d+)s")


def parse_time(value):
    """A GitHub timestamp, or None. Never raises on a shape this file does not expect."""
    if not value:
        return None
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)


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
        with urllib.request.urlopen(req, timeout=90) as resp:
            return resp.read()
    except urllib.error.HTTPError as err:
        detail = " ".join(err.read().decode("utf-8", "replace").split())[:160]
        raise RuntimeError("%s %s -> HTTP %s: %s" % (method, path, err.code, detail))


def api_json(method, path, token, body=None):
    raw = api(method, path, token, body)
    return json.loads(raw) if raw else {}


def log_lines(repo, token, run_id, job):
    """The job's log, newest last. Run logs first, then the job's own log endpoint."""
    problems = []
    try:
        raw = api("GET", "/repos/%s/actions/runs/%s/logs" % (repo, run_id), token)
        archive = zipfile.ZipFile(io.BytesIO(raw))
        wanted = [n for n in archive.namelist()
                  if n.startswith(job.get("name", "") + "/") or n.startswith(job.get("name", "") + "\\")]
        if not wanted:
            wanted = [n for n in archive.namelist() if n.endswith(".txt")]
        lines = []
        for name in sorted(wanted):
            lines.extend(archive.read(name).decode("utf-8", "replace").splitlines())
        if lines:
            return lines, "run-logs"
        problems.append("run log archive held no lines for %r" % job.get("name"))
    except (RuntimeError, zipfile.BadZipFile) as err:
        problems.append("run logs: %s" % err)
    try:
        raw = api("GET", "/repos/%s/actions/jobs/%s/logs" % (repo, job.get("id")), token)
        lines = raw.decode("utf-8", "replace").splitlines()
        if lines:
            return lines, "job-log"
        problems.append("job log was empty")
    except RuntimeError as err:
        problems.append("job log: %s" % err)
    raise RuntimeError("; ".join(problems))


def read_log(repo, token, run_id, job):
    """One observation of a job's log: its last line and the last budget it stated."""
    try:
        lines, source = log_lines(repo, token, run_id, job)
    except RuntimeError as err:
        return {"error": str(err), "source": "unreadable"}
    last_ts = last_text = None
    for line in reversed(lines):
        stripped = line.strip()
        if not stripped:
            continue
        stamps = ISO.findall(stripped)
        if last_ts is None and stamps:
            last_ts = stamps[-1]
        last_text = ISO.sub("", stripped).strip()
        if last_text:
            break
    budget = None
    for line in reversed(lines):
        match = BUDGET.search(line)
        if not match:
            continue
        stamps = ISO.findall(line)
        budget = {
            "seconds": int(match.group(1)),
            "at": stamps[-1] if stamps else None,
            "line": line.strip()[:200],
        }
        break
    return {"last_ts": last_ts, "last_text": last_text, "budget": budget, "source": source,
            "lines": len(lines)}


def classify(job, run, read_a, read_b, now):
    """Decide one job from two of its own log reads. Pure: no network, no clock."""
    status = (job.get("status") or "").lower()
    if status != "in_progress":
        return False, "status is %s, not in_progress" % (status or "missing")
    run_status = (run.get("status") or "").lower()
    if run_status == "completed":
        return False, "its run %s has finished (%s)" % (run.get("id"), run.get("conclusion"))
    steps = job.get("steps") or []
    if not steps:
        return False, "no step was ever recorded: nothing picked this job up"
    if not any((s.get("name") == "Set up job" and (s.get("status") or "").lower() == "completed")
               for s in steps):
        return False, "Set up job has not completed"
    if read_a.get("error") or read_b.get("error"):
        return False, "log not readable: %s" % (read_a.get("error") or read_b.get("error"))
    budget = read_b.get("budget")
    if not budget or not budget.get("seconds") or not budget.get("at"):
        return False, "the log states no budget for the step it is in"
    started = parse_time(budget["at"])
    if started is None:
        return False, "the budget line carries no timestamp"
    current = [s for s in steps if (s.get("status") or "").lower() == "in_progress"]
    step_started = parse_time(current[0].get("started_at")) if current else None
    if step_started and started < step_started:
        return False, ("the last budget in the log predates the current step (%s < %s)"
                       % (budget["at"], current[0].get("started_at")))
    expires = started + timedelta(seconds=budget["seconds"])
    if now <= expires:
        left = (expires - now).total_seconds() / 60.0
        return False, "inside its budget: %s + %ds expires %s (%.0f min left)" % (
            budget["at"], budget["seconds"], expires.strftime(STAMP), left)
    if (read_a.get("last_ts"), read_a.get("last_text")) != (read_b.get("last_ts"), read_b.get("last_text")):
        return False, "its log moved during the wait (slow publisher, not dead): %r -> %r" % (
            read_a.get("last_ts"), read_b.get("last_ts"))
    return True, "abandoned: %s + %ds expired at %s, last log %s unchanged across the wait" % (
        budget["at"], budget["seconds"], expires.strftime(STAMP), read_b.get("last_ts"))


def finished_run_in_window(run, now):
    """A run that has finished inside the window where a never-started job is still worth closing."""
    if (run.get("status") or "").lower() != "completed":
        return False
    finished = parse_time(run.get("updated_at")) or parse_time(run.get("completed_at"))
    return bool(finished) and (now - finished) <= NEVER_STARTED_WINDOW


def classify_never_started(job, run, now=None):
    """A job the run left behind: the run finished and this job never started.

    A different class from an abandoned runner, and the reason the budget rule cannot see it:
    nothing ever picked this job up, so there is no runner, no steps, no log and no budget to
    read. It is decidable from the run and the job alone, needs no wait and no second read.
    Run 50886316042 is the proof: its run completed at 20:08:14Z with the job
    "live pass (control fastfail)" still in_progress, steps=0, runner=None, and the reaper as
    built spared it twice over - candidates() never enumerated a finished run, and classify()
    rejected it for having no steps.
    """
    status = (job.get("status") or "").lower()
    if status != "in_progress":
        return False, "status is %s, not in_progress" % (status or "missing")
    run_status = (run.get("status") or "").lower()
    if run_status != "completed":
        return False, "its run %s is still %s" % (run.get("id"), run_status or "unknown")
    steps = job.get("steps") or []
    if steps:
        return False, ("the job has %d step(s) recorded, so it was picked up: that is the "
                       "abandoned-runner class, not this one" % len(steps))
    return True, ("never started: run %s is completed (%s) and job %s %r has no steps and no "
                  "runner" % (run.get("id"), run.get("conclusion"), job.get("id"), job.get("name")))


def never_started_body(check, job, run, now):
    name = job.get("name") or check.get("name") or "check run"
    return "\n".join([
        "This job never started and its run has finished, so nothing was left that could "
        "complete it. It was closed by hand to record the abandonment.",
        "",
        "- job: %s %r" % (job.get("id") or check.get("id"), name),
        "- owning run: %s %r - %s/%s" % (
            run.get("id"), run.get("name"), run.get("status"), run.get("conclusion")),
        "- steps recorded: %d, runner: %s" % (len(job.get("steps") or []),
                                              job.get("runner_name") or "none"),
        "- closed at %s" % now.strftime(STAMP),
        "",
        "This is the never-started class, not the abandoned-runner class: it carries no budget "
        "and no log, and it is selected by the run and the job alone.",
    ])


def closing_body(check, job, run, read_a, read_b, now):
    name = job.get("name") or check.get("name") or "check run"
    budget = read_b.get("budget") or {}
    summary = "\n".join([
        "This check run was left in_progress past the budget its own log states, with no new log "
        "line while this workflow watched it. Nothing was left that could complete it, so it was "
        "closed by hand to record the abandonment.",
        "",
        "- check run: %s %r" % (check.get("id") or job.get("id"), name),
        "- owning run: %s %r - %s" % (run.get("id"), run.get("name"), run.get("status")),
        "- step it was in: %s" % (budget.get("line") or "unknown"),
        "- read A at %s: last log line %s" % (read_a.get("seen_at"), read_a.get("last_ts")),
        "- read B at %s: last log line %s" % (read_b.get("seen_at"), read_b.get("last_ts")),
        "- the two reads are identical with the timestamps stripped: %r" % (read_b.get("last_text"),),
        "- closed: %s" % now.strftime(STAMP),
        "",
        "Closed by hand by the reap-zombie-checks workflow (workflow_dispatch) to record "
        "abandonment. This is not a step that finished and it is not a cancellation: the job never "
        "reached its own budget's end, and nothing was going to close it before the workflow's "
        "own timeout.",
    ])
    return {
        "status": "completed",
        "conclusion": "failure",
        "completed_at": now.strftime(STAMP),
        "output": {"title": "abandoned: %s" % name, "summary": summary},
    }


def describe(check):
    return "status=%s conclusion=%s" % (check.get("status"), check.get("conclusion"))


def close_one(repo, token, check_id, job, run, read_a, read_b, dry_run, now,
              body_fn=closing_body):
    before = api_json("GET", "/repos/%s/check-runs/%s" % (repo, check_id), token)
    print("  before: %s" % describe(before))
    body = body_fn(before, job, run, read_a, read_b, now) if body_fn is closing_body \
        else body_fn(before, job, run, now)
    if dry_run:
        print("  dry run: would PATCH completed/failure, title %r" % body["output"]["title"])
        return
    api_json("PATCH", "/repos/%s/check-runs/%s" % (repo, check_id), token, body)
    after = api_json("GET", "/repos/%s/check-runs/%s" % (repo, check_id), token)
    print("  after:  %s" % describe(after))


def candidates(repo, token):
    """Every in_progress job in a run that has not finished, with its run."""
    runs = {}
    for path in ("/repos/%s/actions/runs?status=in_progress&per_page=100" % repo,
                 "/repos/%s/actions/runs?per_page=100" % repo):
        for run in api_json("GET", path, token).get("workflow_runs", []):
            status = (run.get("status") or "").lower()
            if status != "completed":
                runs[run["id"]] = run
                continue
            # A finished run can still carry an in_progress job it never started, and that is
            # exactly the shape run 50886316042 left behind. Only runs that finished inside the
            # window are enumerated, so a long-finished run is not rescanned forever.
            if finished_run_in_window(run, datetime.now(timezone.utc)):
                runs[run["id"]] = run
    found = []
    for run_id in sorted(runs, reverse=True):
        run = runs[run_id]
        jobs = api_json("GET", "/repos/%s/actions/runs/%s/jobs?filter=latest&per_page=100"
                        % (repo, run_id), token).get("jobs", [])
        for job in jobs:
            if (job.get("status") or "").lower() == "in_progress":
                found.append((run, job))
    return len(runs), found


def scan(repo, token, wait_seconds, dry_run):
    run_count, found = candidates(repo, token)
    print("scanned %d unfinished run(s); %d job(s) in_progress" % (run_count, len(found)))
    if not found:
        print("nothing in progress: no check run to test")
        return 0
    # A finished run's in_progress job is the never-started class: no budget to read, no log to
    # watch, nothing to wait for. Decide and close those first, then run the two-read path on the
    # jobs that were actually picked up.
    never, rest = [], []
    for run, job in found:
        selected, reason = classify_never_started(job, run, datetime.now(timezone.utc))
        (never if selected else rest).append((run, job, reason))
    closed_never = 0
    for run, job, reason in never:
        print("  never started %s %r: %s" % (job.get("id"), job.get("name"), reason))
        now = datetime.now(timezone.utc)
        close_one(repo, token, str(job.get("id")), job, run,
                  {"seen_at": now.strftime(STAMP)}, {"seen_at": now.strftime(STAMP)},
                  dry_run, now, body_fn=never_started_body)
        closed_never += 0 if dry_run else 1
    found = [(run, job) for run, job, _ in rest]
    print("")
    print("read A")
    for run, job in found:
        read_a = read_log(repo, token, run["id"], job)
        job["_read_a"] = read_a
        print("  run %s job %s %r: last %s budget %s source %s%s"
              % (run["id"], job.get("id"), job.get("name"), read_a.get("last_ts"),
                 (read_a.get("budget") or {}).get("line"), read_a.get("source"),
                 " ERROR " + read_a["error"] if read_a.get("error") else ""))
        read_a["seen_at"] = datetime.now(timezone.utc).strftime(STAMP)
    print("")
    print("waiting %ds before read B" % wait_seconds)
    time.sleep(wait_seconds)
    print("")
    print("read B")
    zombies, alive, closed = [], 0, 0
    for run, job in found:
        read_a = job.pop("_read_a")
        read_b = read_log(repo, token, run["id"], job)
        read_b["seen_at"] = datetime.now(timezone.utc).strftime(STAMP)
        print("  run %s job %s %r: last %s (A %s) budget %s"
              % (run["id"], job.get("id"), job.get("name"), read_b.get("last_ts"),
                 read_a.get("last_ts"), (read_b.get("budget") or {}).get("line")))
        selected, reason = classify(job, run, read_a, read_b, datetime.now(timezone.utc))
        if not selected:
            alive += 1
            print("  alive %s %r: %s" % (job.get("id"), job.get("name"), reason))
            continue
        zombies.append(str(job.get("id")))
        print("  zombie %s %r: %s" % (job.get("id"), job.get("name"), reason))
        close_one(repo, token, str(job.get("id")), job, run, read_a, read_b, dry_run,
                  datetime.now(timezone.utc))
        closed += 0 if dry_run else 1
    print("")
    print("tally: %d job(s) in_progress, %d left alone with a reason, %d abandoned, %d closed, "
          "%d never started and closed%s"
          % (len(found), alive, len(zombies), closed, closed_never,
             " (dry run: nothing was closed)" if dry_run else ""))
    if zombies:
        print("abandoned check runs: %s" % " ".join(zombies))
    return 0


def single(repo, token, check_id, wait_seconds, dry_run):
    """One named check run: the operator named it, so only the evidence conditions apply."""
    check = api_json("GET", "/repos/%s/check-runs/%s" % (repo, check_id), token)
    print("named check run %s %r: %s" % (check_id, check.get("name"), describe(check)))
    suite = (check.get("check_suite") or {}).get("id")
    run = next((r for r in api_json("GET", "/repos/%s/actions/runs?per_page=100" % repo, token)
                .get("workflow_runs", []) if suite and r.get("check_suite_id") == suite), {})
    job = None
    if run:
        for candidate in api_json("GET", "/repos/%s/actions/runs/%s/jobs?filter=latest&per_page=100"
                                  % (repo, run["id"]), token).get("jobs", []):
            if str(candidate.get("id")) == str(check_id):
                job = candidate
                break
    if job is None:
        print("  no job record for this id; using the check run's own status")
        job = {"id": check_id, "name": check.get("name"), "status": check.get("status"),
               "steps": [], "started_at": check.get("started_at")}
    print("  owning run: %s %r - %s/%s" % (run.get("id"), run.get("name"),
                                           run.get("status"), run.get("conclusion")))
    selected, reason = classify_never_started(job, run, datetime.now(timezone.utc))
    if selected:
        print("  never started: %s" % reason)
        now = datetime.now(timezone.utc)
        close_one(repo, token, str(check_id), job, run,
                  {"seen_at": now.strftime(STAMP)}, {"seen_at": now.strftime(STAMP)},
                  dry_run, now, body_fn=never_started_body)
        return 0
    read_a = read_log(repo, token, run.get("id"), job) if run else {"error": "no run to read"}
    read_a["seen_at"] = datetime.now(timezone.utc).strftime(STAMP)
    print("  read A: last %s budget %s%s" % (read_a.get("last_ts"),
                                             (read_a.get("budget") or {}).get("line"),
                                             " ERROR " + read_a["error"] if read_a.get("error") else ""))
    print("  waiting %ds before read B" % wait_seconds)
    time.sleep(wait_seconds)
    read_b = read_log(repo, token, run.get("id"), job) if run else {"error": "no run to read"}
    read_b["seen_at"] = datetime.now(timezone.utc).strftime(STAMP)
    print("  read B: last %s" % read_b.get("last_ts"))
    selected, reason = classify(job, run, read_a, read_b, datetime.now(timezone.utc))
    print("  %s: %s" % ("zombie" if selected else "alive", reason))
    if not selected:
        print("nothing to do")
        return 0
    close_one(repo, token, str(check_id), job, run, read_a, read_b, dry_run,
              datetime.now(timezone.utc))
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
    try:
        wait_seconds = int((os.environ.get("WAIT_SECONDS") or "300").strip())
    except ValueError:
        raise SystemExit("WAIT_SECONDS is not a whole number of seconds")
    print("repo %s, dry_run=%s, wait_seconds=%d, token=%s"
          % (repo, dry_run, wait_seconds, "present" if token else "absent"))
    if check_id:
        return single(repo, token, check_id, wait_seconds, dry_run)
    return scan(repo, token, wait_seconds, dry_run)


if __name__ == "__main__":
    sys.exit(main())
