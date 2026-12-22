#!/usr/bin/env python3
"""The verdict-branch capture, run against a real repository: who wrote each commit.

C15's check decides identities; this proves the capture hands it the right ones, from git itself
rather than from a fixture's opinion. Two commits are made on a throwaway branch, each with a
different author and committer, and the capture has to report both exactly, in order, with the
parent chain and the branch's tip.

usage: python3 tests/verdict-writer-branch/test_capture.py
exit 0 when every case passes, 1 when one does not.
"""
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
CAPTURE = ROOT / "checks" / "capture_verdict_branch.sh"


def git(repo, *args, env=None):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, env=env, check=True).stdout


def commit(repo, path, text, name, email, when):
    (repo / path).write_text(text)
    git(repo, "add", path)
    env = {"GIT_AUTHOR_NAME": name, "GIT_AUTHOR_EMAIL": email,
           "GIT_COMMITTER_NAME": name, "GIT_COMMITTER_EMAIL": email,
           "GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when,
           "PATH": "/usr/bin:/bin", "HOME": str(repo)}
    git(repo, "-c", "user.name=x", "-c", "user.email=x@x", "commit", "-qm", text, env=env)
    return git(repo, "rev-parse", "HEAD").strip()


def main():
    failures = 0
    repo = pathlib.Path(tempfile.mkdtemp())
    git(repo, "init", "-q", "-b", "verdicts/1")
    a = commit(repo, "v1.txt", "verdict cycle 1 PASS", "logagent", "logagent@ins-labs.invalid", "2026-12-22T09:00:00Z")
    b = commit(repo, "v2.txt", "verdict cycle 2 PASS", "runner", "runner@github.invalid", "2026-12-22T09:01:00Z")
    out = subprocess.run(["bash", str(CAPTURE), str(repo), "verdicts/1"], capture_output=True, text=True)
    try:
        assert out.returncode == 0, f"capture failed: {out.stderr[-300:]}"
        rows = [l.split("\t") for l in out.stdout.splitlines() if l and not l.startswith("#")]
        assert len(rows) == 2, out.stdout
        assert rows[0][0] == a and rows[1][0] == b, "rows are not the commits, oldest first"
        assert rows[0][2:4] == ["logagent", "logagent@ins-labs.invalid"], rows[0]
        assert rows[1][2:4] == ["runner", "runner@github.invalid"], rows[1]
        assert rows[0][1] == "-", "the first commit's parent is not '-'"
        assert rows[1][1] == a, "the second commit's parent is not the first"
        assert f"branch=verdicts/1" in out.stdout and f"tip: {b}" in out.stdout, out.stdout[:200]
        print("  capture: ok (two commits, both identities, parent chain, branch and tip)")
    except AssertionError as exc:
        failures += 1
        print(f"  capture: FAIL {exc}")
    print(f"{1 - failures}/1 cases pass")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
