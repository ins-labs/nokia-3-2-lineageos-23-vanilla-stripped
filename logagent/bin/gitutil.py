"""Git helpers shared by the attempt side and the log-agent side.

Local only: a bare repo created by preflight stands in for the attempt's
origin.  Every branch operation is a whole-file replay onto the remote tip,
which is safe because each file has exactly one writer (§15.7).
"""
import datetime
import os
import subprocess
import time

ZERO = "0" * 40


def utc_now():
    return datetime.datetime.now(datetime.timezone.utc)


def iso(dt=None):
    dt = dt or utc_now()
    return dt.strftime("%Y-%m-%dT%H:%M:%S.") + f"{dt.microsecond // 1000:03d}Z"


def mono():
    return round(time.monotonic(), 3)


def run(args, cwd=None, check=True, env=None, data=None):
    e = dict(os.environ)
    e.update(env or {})
    p = subprocess.run(args, cwd=cwd, capture_output=True, env=e, input=data)
    p.out = p.stdout.decode("utf-8", "replace")
    p.err = p.stderr.decode("utf-8", "replace")
    if check and p.returncode != 0:
        raise RuntimeError(f"cmd failed rc={p.returncode}: {' '.join(args)}\n{p.err.strip()}")
    return p


def ls_remote(target, refs=None):
    """One ls-remote for every head (the 2 s poll in §15.7/§15.8 is one call).

    `target` is either the bare origin's path or a clone; for a clone the
    configured `origin` remote is queried, so the answer is always the
    remote's tip, never the clone's stale local ref.
    """
    if os.path.exists(os.path.join(target, ".git")):
        args = ["git", "-C", target, "ls-remote", "--heads", "origin"]
    else:
        args = ["git", "ls-remote", "--heads", target]
    p = run(args + (refs or []), check=False)
    out = {}
    if p.returncode != 0:
        return out
    for line in p.out.splitlines():
        if "\t" not in line:
            continue
        sha, ref = line.split("\t", 1)
        out[ref] = sha
    return out


def read_blob(repo, sha, path):
    """Bytes of <path> in commit <sha>, or None when absent."""
    p = run(["git", "-C", repo, "cat-file", "blob", f"{sha}:{path}"], check=False)
    return p.stdout if p.returncode == 0 else None


def fetch_to_ref(repo, branch, local_ref):
    """Fetch refs/heads/<branch> into refs/remotes/o/<branch>; returns its sha."""
    p = run(["git", "-C", repo, "fetch", "-q", "origin", f"+refs/heads/{branch}:{local_ref}"], check=False)
    if p.returncode != 0:
        return None
    q = run(["git", "-C", repo, "rev-parse", "--verify", local_ref], check=False)
    return q.out.strip() if q.returncode == 0 else None


def remote_ref(branch):
    return "refs/remotes/o/" + branch


class BranchWriter:
    """Sole writer of one file on one branch.

    commit(files, message) rebuilds the commit as <remote tip> + my files and
    pushes it.  Because the writer is the only writer of those files, replay
    never conflicts; a rejected push therefore means a second writer or a
    force-push, and is reported (the hook refuses it first).
    """

    def __init__(self, repo, branch, author_name, author_email):
        self.repo = repo
        self.branch = branch
        self.name = author_name
        self.email = author_email
        self.attempts_log = []

    def commit(self, files, message):
        last = ""
        for attempt in range(1, 3):
            refs = ls_remote(self.repo, ["refs/heads/" + self.branch])
            tip = refs.get("refs/heads/" + self.branch)
            if tip:
                # the objects must exist locally before read-tree can use the tip
                fetched = fetch_to_ref(self.repo, self.branch, remote_ref(self.branch))
                if fetched:
                    tip = fetched
            idx = os.path.join("/tmp", f"idx-{os.getpid()}-{time.monotonic_ns()}")
            env = {"GIT_INDEX_FILE": idx}
            try:
                run(["git", "-C", self.repo, "read-tree", tip if tip else "--empty"], env=env)
                for path, data in files.items():
                    blob = run(["git", "-C", self.repo, "hash-object", "-w", "--stdin"], data=data).out.strip()
                    run(["git", "-C", self.repo, "update-index", "--add", "--cacheinfo",
                         f"100644,{blob},{path}"], env=env)
                tree = run(["git", "-C", self.repo, "write-tree"], env=env).out.strip()
                args = ["git", "-C", self.repo, "commit-tree", tree, "-m", message]
                if tip:
                    args += ["-p", tip]
                stamp = iso()
                cenv = {"GIT_AUTHOR_NAME": self.name, "GIT_AUTHOR_EMAIL": self.email,
                        "GIT_COMMITTER_NAME": self.name, "GIT_COMMITTER_EMAIL": self.email,
                        "GIT_AUTHOR_DATE": stamp, "GIT_COMMITTER_DATE": stamp}
                commit = run(args, env=cenv).out.strip()
                p = run(["git", "-C", self.repo, "push", "-q", "origin",
                         f"{commit}:refs/heads/{self.branch}"], check=False)
                self.attempts_log.append({"attempt": attempt, "tip_before": tip, "sha": commit,
                                          "ok": p.returncode == 0, "stderr": p.err.strip()})
                if p.returncode == 0:
                    return {"ok": True, "sha": commit, "attempts": attempt, "stderr": ""}
                last = p.err.strip()
                time.sleep(0.1)
            finally:
                try:
                    os.unlink(idx)
                except OSError:
                    pass
        return {"ok": False, "sha": None, "attempts": 2, "stderr": last}
