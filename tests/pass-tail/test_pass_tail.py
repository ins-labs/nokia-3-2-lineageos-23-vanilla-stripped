#!/usr/bin/env python3
"""The two files a lane's reader needs must be on the run's branch, with no credential in them.

The pass log (harness.yml redirects run-pass.sh's stdout+stderr into
/mnt/romtest/pass-<variant>.out) is the record that says why a lane stopped; live-push.log is the
only place the pushed sizes exist, which is what a feed-size change is proven by. Neither reached
the branch, so both were unreachable without the artifact endpoint.

The branch is on a public repository and every push is built with the job token inside the remote
URL (https://x-access-token:$TOKEN@github.com/...), so a line of host output that quotes a git
error would publish that token. Every text feed therefore goes through redact() first.

This runs the real live_publish() out of scripts/lib.sh against a local bare repo standing in for
github.com (a git insteadOf rewrite, so no token and no network) and checks: the pass tail is the
last 300 lines of a known log byte for byte, live-push.log is carried whole, the whole pass log is
never published, and every credential shape lands as a placeholder with none of the fake values
left - in the tail, in live-push.log and in the console feed that was already going through this
path.
"""
import os, pathlib, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
PUSH_FEED = pathlib.Path(__file__).resolve().parents[2] / "scripts" / "push-feed.sh"
LIB = ROOT / "scripts/lib.sh"

FAKES = {
    "url": "https://x-access-token:ghs_FAKEserver1234567890@github.com/ins-labs/x.git",
    "xaccess": "x-access-token:FAKEtoken999@",
    "ghp": "ghp_FAKEpersonal1234567890",
    "pat": "github_pat_FAKEfinegrained_1234567890",
    "ghs": "ghs_FAKEserver1234567890",
}
PLACEHOLDERS = ["[REDACTED:url-credentials]", "[REDACTED:x-access-token]",
                "[REDACTED:ghp]", "[REDACTED:github_pat]", "[REDACTED:ghs]"]


def extract_function(text, name):
    start = text.index(f"{name}() {{")
    end = text.index("\n}\n", start) + 3
    return text[start:end]


class Lane:
    """One run dir, one bare remote, and the real live_publish()/redact() pointed at both."""

    def __init__(self, run_id, variant="control", serial="[    0.000000] guest line\n"):
        self.root = pathlib.Path(tempfile.mkdtemp())
        self.run_id = run_id
        self.variant = variant
        self.out = self.root / f"out-{variant}"
        self.out.mkdir()
        (self.out / "serial.log").write_text(serial)
        self.pass_log = self.root / f"pass-{variant}.out"
        self.remote = self.root / "remote.git"
        subprocess.run(["git", "init", "-q", "--bare", str(self.remote)], check=True)
        cfg = self.root / "gitconfig"
        cfg.write_text('[url "file://%s"]\n\tinsteadOf = https://x-access-token:dummy@'
                       'github.com/test/repo.git\n' % self.remote)
        self.env = dict(os.environ, HOME=str(self.root), GIT_CONFIG_GLOBAL=str(cfg),
                        GIT_TERMINAL_PROMPT="0", GITHUB_RUN_ID=str(run_id),
                        GITHUB_REPOSITORY="test/repo", GH_TOKEN="dummy",
                        PASS_LOG=str(self.pass_log))

    def publish(self, **extra_env):
        funcs = self.root / "funcs.sh"
        funcs.write_text(extract_function(LIB.read_text(), "redact") + "\n" +
                         extract_function(LIB.read_text(), "live_publish") + "\n" +
                         # C4 moved the push and its bookkeeping line into push-feed.sh, and
                         # live_publish calls it; a world with only lib.sh has no publisher.
                         extract_function(PUSH_FEED.read_text(), "push_feed"))
        env = dict(self.env, **{k: str(v) for k, v in extra_env.items()})
        run = subprocess.run(["bash", "-c", '. "$1"; live_publish "$2"', "sh", str(funcs), str(self.out)],
                             env=env, capture_output=True, text=True)
        if run.returncode != 0:
            raise AssertionError(f"live_publish exited {run.returncode}: {run.stderr}")

    def show(self, name):
        got = subprocess.run(["git", f"--git-dir={self.remote}", "show",
                              f"refs/heads/run-logs/{self.run_id}:logs/{self.run_id}-{self.variant}-{name}"],
                             capture_output=True, text=True)
        return got.stdout if got.returncode == 0 else None

    def file(self, path):
        got = subprocess.run(["git", f"--git-dir={self.remote}", "show",
                              f"refs/heads/run-logs/{self.run_id}:{path}"],
                             capture_output=True, text=True)
        return got.stdout if got.returncode == 0 else None

    def console(self):
        return self.file(f"logs/{self.run_id}-{self.variant}.log")


def main():
    # 1. A clean log passes through untouched and the tail is the log's own tail.
    known = "".join(f"pass log line {i}\n" for i in range(1, 501))
    lane = Lane(9999)
    lane.pass_log.write_text(known)
    push_log = ("2026-12-21T18:00:00Z pushed console=1024 logcat=0 host=0 bytes\n"
                "2026-12-21T18:00:15Z pushed console=2048 logcat=0 host=0 bytes\n")
    (lane.out / "live-push.log").write_text(push_log)
    lane.publish()

    tail = lane.show("pass-tail.txt")
    assert tail is not None, "no pass-tail on the branch"
    lines = tail.splitlines()
    assert lines == [f"pass log line {i}" for i in range(201, 501)], f"tail is not lines 201-500 ({len(lines)})"
    assert tail == "".join(f"pass log line {i}\n" for i in range(201, 501)), "a clean tail was altered"
    print(f"ok pass-tail: lines 201-500, byte-identical ({len(lines)} lines)")

    assert lane.show("live-push.log") == push_log, "live-push.log was not carried whole"
    print("ok live-push: the publisher's record carried whole and unaltered")

    # The switch that used to publish the whole pass log is gone; setting it must not bring the
    # file back, because the drop is a decision and not an accident.
    lane.publish(LIVE_PUBLISH_PASS_LOG=1)
    assert lane.show("pass.log") is None, "the whole pass log was published"
    print("ok pass.log: never published, not even when asked for")

    # 2. A credential in the pass log reaches the branch as a placeholder, never as a value.
    dirty = "".join([
        "pass log line 1\n",
        f"fatal: unable to access '{FAKES['url']}/': 403\n",
        f"retrying with {FAKES['xaccess']} next\n",
        f"token in env: {FAKES['ghp']}\n",
        f"token in env: {FAKES['pat']}\n",
        f"token in env: {FAKES['ghs']}\n",
    ])
    lane2 = Lane(9998, serial=f"[ 0.1] host said {FAKES['url']}\n[ 0.2] and {FAKES['ghp']}\n")
    lane2.pass_log.write_text(dirty)
    (lane2.out / "live-push.log").write_text(f"pushed with {FAKES['pat']}\n")
    lane2.publish()

    tail2 = lane2.show("pass-tail.txt")
    assert tail2 is not None, "no pass-tail for the dirty log"
    for name, value in FAKES.items():
        assert value not in tail2, f"the {name} value survived into the published tail"
    for ph in PLACEHOLDERS:
        assert ph in tail2, f"{ph} missing from the published tail"
    print(f"ok pass-tail redaction: all {len(FAKES)} shapes replaced, no fake value survives")

    push2 = lane2.show("live-push.log")
    assert FAKES["pat"] not in push2 and "[REDACTED:github_pat]" in push2, "live-push.log was not redacted"
    print("ok live-push redaction: the token became a placeholder")

    console = lane2.console()
    assert console is not None, "no console feed on the branch"
    assert FAKES["url"] not in console and FAKES["ghp"] not in console, "the console feed published a token"
    assert "[REDACTED:url-credentials]" in console and "[REDACTED:ghp]" in console, "the console feed was not redacted"
    print("ok console feed redaction: the feed that already existed publishes placeholders, not tokens")

    print("pass-tail: all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
