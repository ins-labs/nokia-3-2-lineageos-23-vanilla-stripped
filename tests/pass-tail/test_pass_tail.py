#!/usr/bin/env python3
"""The three files a lane's reader needs must be on the run's branch, not only behind an
artifact endpoint that 401s.

The pass log (harness.yml redirects run-pass.sh's stdout+stderr into
/mnt/romtest/pass-<variant>.out) is the record that says why a lane stopped; live-push.log is the
only place the pushed sizes exist, which is what a feed-size change is proven by. Neither reached
the branch, so both were unreachable without the artifact.

This runs the real live_publish() out of scripts/lib.sh against a local bare remote standing in
for github.com (a git insteadOf rewrite, so no token and no network) and checks each file it
pushes: the pass tail is the last 300 lines of a known log verbatim, live-push.log is carried
whole, the full pass log lands only on the final call and is the whole log, and a log over the
cap lands with the cap named in the file instead of looking complete.
"""
import os, pathlib, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
LIB = ROOT / "scripts/lib.sh"


def extract_function(text, name):
    start = text.index(f"{name}() {{")
    end = text.index("\n}\n", start) + 3
    return text[start:end]


class Lane:
    """One run dir, one bare remote, and the real live_publish() pointed at both."""

    def __init__(self, run_id, variant="control"):
        self.root = pathlib.Path(tempfile.mkdtemp())
        self.run_id = run_id
        self.variant = variant
        self.out = self.root / f"out-{variant}"
        self.out.mkdir()
        (self.out / "serial.log").write_text("[    0.000000] guest line\n")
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

    def publish(self, final=False, cap=None):
        funcs = self.root / "funcs.sh"
        funcs.write_text(extract_function(LIB.read_text(), "live_publish"))
        env = dict(self.env)
        if final:
            env["LIVE_PUBLISH_PASS_LOG"] = "1"
        if cap is not None:
            env["PASS_LOG_CAP_BYTES"] = str(cap)
        run = subprocess.run(["bash", "-c", '. "$1"; live_publish "$2"', "sh", str(funcs), str(self.out)],
                             env=env, capture_output=True, text=True)
        if run.returncode != 0:
            raise AssertionError(f"live_publish exited {run.returncode}: {run.stderr}")

    def show(self, name):
        got = subprocess.run(["git", f"--git-dir={self.remote}", "show",
                              f"refs/heads/run-logs/{self.run_id}:logs/{self.run_id}-{self.variant}-{name}"],
                             capture_output=True, text=True)
        return got.stdout if got.returncode == 0 else None


def main():
    known = "".join(f"pass log line {i}\n" for i in range(1, 501))
    push_log = ("2026-12-21T18:00:00Z pushed console=1024 logcat=0 host=0 bytes\n"
                "2026-12-21T18:00:15Z pushed console=2048 logcat=0 host=0 bytes\n")

    lane = Lane(9999)
    lane.pass_log.write_text(known)
    (lane.out / "live-push.log").write_text(push_log)
    lane.publish()

    tail = lane.show("pass-tail.txt")
    assert tail is not None, "no pass-tail on the branch"
    lines = tail.splitlines()
    assert lines == [f"pass log line {i}" for i in range(201, 501)], f"tail is not lines 201-500 ({len(lines)})"
    print(f"ok pass-tail: lines 201-500 verbatim ({len(lines)} lines)")

    assert lane.show("live-push.log") == push_log, "live-push.log was not carried whole"
    print("ok live-push: the publisher's record carried whole")

    assert lane.show("pass.log") is None, "the full pass log was pushed on a periodic cycle"
    print("ok pass.log absent on a periodic cycle (it lands once, at the end)")

    grown = known + "".join(f"pass log line {i}\n" for i in range(501, 506))
    lane.pass_log.write_text(grown)
    lane.publish(final=True)

    full = lane.show("pass.log")
    assert full == grown, f"the full pass log is not the whole log ({len((full or '').splitlines())} lines)"
    print(f"ok pass.log on the final call: the whole log ({len(full.splitlines())} lines)")

    lines = lane.show("pass-tail.txt").splitlines()
    assert lines == [f"pass log line {i}" for i in range(206, 506)], f"tail did not move with the log ({len(lines)})"
    print("ok pass-tail moves with the log: 206-505, it does not append")

    lane.publish(final=True, cap=100)
    capped = lane.show("pass.log")
    assert capped is not None and capped.startswith(grown[-100:]), "the capped log does not keep the log's last 100 bytes"
    marker = [l for l in capped.splitlines() if "HARNESS-PASSLOG-FEED-TRUNCATED" in l]
    assert marker, "a capped pass log does not say it was capped"
    assert "the last 100 of" in marker[0] and str(len(grown)) in marker[0], f"the cap marker does not name the numbers: {marker[0]}"
    assert "artifact pass-control as pass-control.out" in marker[0], f"the marker does not name a file the artifact holds: {marker[0]}"
    print(f"ok cap: {len(capped.encode())} bytes, keeps the log's last 100, marker names artifact pass-control / pass-control.out")

    print("pass-tail: all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
