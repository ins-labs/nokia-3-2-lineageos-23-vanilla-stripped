#!/usr/bin/env python3
"""The lane's log-agent supervisor: bring the owner side up, hand over, and halt on a FAIL.

Moos's ruling (2026-12-22): the grader is the other party's, it polls the public refs on its
own schedule, and the lane holds no credential for it.  So this does, in this order:

  1. preflight: the owner's refs (`ins/announce`, `ins/halt`, `ins/halt-ready`) and the eight
     `logs/<run>/<src>` branches, then one forwarder per source, each tailing the lane's own
     capture file.
  2. the guest console loop (logcat, dmesg, tombstone-anr off the console: this image has no
     adbd) and its readiness check.  A guest feed with no guest line in it is not quiet, it is
     uncaptured: `GUEST-FEED-ABSENT`, the lane stops.
  3. the handover: `ins/halt-ready/<run>` is pushed with the run id, the eight branch names and
     a timestamp, and the push result is printed.  A reader can tell "handed over" from
     "tried and failed": `HANDOVER ... push=ok` or `LANE-STOP reason="the handover push failed"`.
  4. the halt path, and only the halt path: if `moos/verdict/<run>` already exists on the
     grader's public repo and says FAIL / STALLED_PIPE / LOG_BRANCH_STALLED, print the alert
     that caused it, then kill the lane's process group, then exit 5.  The lane may learn
     "the grader said FAIL"; it can never conclude PASS on its own.  If no verdict has appeared
     by `--handover-wait`, it records `HANDOVER-PENDING` and lets the job finish rather than
     holding a runner on another repo's schedule.

Record lines: LANE-START, FORWARDER, GUEST-FEED, READY, HANDOVER, VERDICT, ALERT, KILL,
LANE-FAIL, HANDOVER-PENDING, LANE-END, LANE-STOP.
"""
import argparse
import json
import os
import signal
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
HALT_ON = {"FAIL", "STALLED_PIPE", "LOG_BRANCH_STALLED"}
sys.path.insert(0, HERE)
from gitutil import BranchWriter, iso, ls_remote  # noqa: E402
from layout import Layout  # noqa: E402

STOP = False

# §15.1 source 8 (loki) has no live path on this lane, and none can be added from inside it: the
# only writer of loki.feed is scripts/loki-logcat.py's capture_loki, which reads `adb logcat`, and
# this image has no adbd (the guest's logcat comes off the console instead - see guestfeed.py);
# the push path needs LOKI_URL/LOKI_USER/LOKI_TOKEN and lane-boot-control.yml configures none of
# them. A lane that requires it therefore cannot get a live source: it can only wait out the
# capture wait and exit 4, which is neither live nor recorded. Run 51094857594 did exactly that
# after 1800s, with loki.feed at 0 bytes and its branch carrying only the forwarder's heartbeats.
# So the lane declares the absence, writes the reason where the evidence step can carry it, and
# does not wait on it. A lane that names it with --require-captures still has to have it.
ABSENT_BY_DESIGN = {
    "loki": ("no adbd on this image: scripts/loki-logcat.py is the only writer of loki.feed and it "
             "reads `adb logcat`, while the guest's logcat comes off the console (guestfeed.py); and "
             "no LOKI_URL/LOKI_USER/LOKI_TOKEN is configured for this lane, so there is no push "
             "endpoint either"),
}


def on_term(signum, frame):
    global STOP
    STOP = True


def say(line):
    print(line, flush=True)


class Supervisor:
    def __init__(self, a):
        self.a = a
        self.children = {}
        self.work = a.work
        self.run = a.run
        self.cfg = None
        self.verdicts = []
        self._cache = None       # the scratch repo the grader's refs are fetched into
        self._fetched = set()
        self.guest_captures = {}
        self.guest_feed_state = "unknown"   # ready | partial ... | unknown
        self.empty_seen = False  # the grader's verdict.json exists and carries nothing yet
        self.absent_records = []  # captures this lane declares absent, with the reason and record

    def spawn(self, name, script, extra):
        log = open(os.path.join(self.cfg["out"], f"{name}.log"), "ab")
        p = subprocess.Popen([sys.executable, os.path.join(HERE, script)] + extra,
                             stdout=log, stderr=subprocess.STDOUT, cwd=self.work)
        self.children[name] = p
        return p

    def stop_children(self):
        for name, p in list(self.children.items()):
            if p.poll() is None:
                p.terminate()
        time.sleep(0.4)
        for name, p in list(self.children.items()):
            if p.poll() is None:
                p.kill()

    # ---------- 1 and 2: the owner side ----------
    def start_owner_side(self):
        os.makedirs(self.work, exist_ok=True)
        # the parties go through to preflight: it is preflight that installs each clone's
        # refgate and writes the ref map the hook enforces, so a supervisor told "both parties are
        # ins" that left preflight at the defaults would have its own verifier refused as a
        # stranger - which is exactly what the same-party arm hit first.
        extra = ["--work", self.work, "--run", self.run, "--captures", self.a.captures,
                 "--owner-party", self.a.owner_party,
                 "--log-agent-party", self.a.log_agent_party,
                 "--preflight", "--cycle-min", str(self.a.cycle_min),
                 "--cycle-max", str(self.a.cycle_max),
                 "--reply-timeout", str(self.a.reply_timeout)]
        for item in self.a.capture:
            extra += ["--capture", item]
        # #48: two of the eight capture files are the pass's own, and the pass writes them at the
        # run root - serial.log from the console tap, guest-logcat.txt from loki-logcat.py - while
        # lanestart joins a relative DEFAULT_CAPTURE name to the captures dir. A forwarder tailing
        # <captures>/serial.log or <captures>/guest-logcat.txt therefore tails a file nothing
        # writes, and for serial-hvc1 the readiness rule already reads the run root, so the lane
        # could report a source present that its forwarder never saw. The forwarder moves, not the
        # pass: the pass's capture is the measurement and must not change, and the run root is
        # where the readiness rule and the artifact already look. An operator --capture for either
        # source still wins, so this adds a default and never overrides a caller.
        lane_out = os.path.dirname(self.a.console)
        given = {item.partition("=")[0] for item in self.a.capture}
        for src, path in (("serial-hvc1", self.a.console),
                          ("logcat", os.path.join(lane_out, "guest-logcat.txt"))):
            if src not in given:
                extra += ["--capture", f"{src}={path}"]
        p = subprocess.run([sys.executable, os.path.join(HERE, "lanestart.py")] + extra,
                           capture_output=True, text=True, cwd=self.work)
        for line in p.stdout.splitlines():
            say(f"FORWARDER {line}")
        if p.returncode != 0:
            say(f'LANE-STOP reason="forwarders did not start rc={p.returncode}" '
                f'detail="{p.stderr.strip()[:200]}"')
            return 3
        self.cfg = json.load(open(os.path.join(self.work, "config.json")))
        # preflight runs with --fresh and recreates the work tree, so the assignment record is
        # written after it, into the run's own out/ directory, where it survives.
        if getattr(self, "assignment", None):
            out = self.cfg.get("out") or os.path.join(self.work, "out")
            os.makedirs(out, exist_ok=True)
            with open(os.path.join(out, "assignment.json"), "w") as f:
                json.dump(self.assignment, f, indent=2, sort_keys=True)
                f.write("\n")
        # the lane writes its process-group id where the lane keeps its own files; point the
        # run's config at it, so a grader that shares this host can find the lane it grades
        if self.a.lane_pgid_file:
            self.cfg["lane_pgid_file"] = self.a.lane_pgid_file
            with open(os.path.join(self.work, "config.json"), "w") as f:
                json.dump(self.cfg, f, indent=2, sort_keys=True)

        guest = subprocess.Popen([sys.executable, os.path.join(HERE, "guestfeed.py"),
                                  "--console", self.a.console, "--out", self.a.captures,
                                  "--ready-wait", str(self.a.guest_ready_wait)],
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.children["guestfeed"] = guest
        # the loop may spend ready-wait waiting for the console file to appear and ready-wait
        # more waiting for the guest's first lines, so the supervisor's own bound is both
        deadline = time.time() + 2 * self.a.guest_ready_wait + 60
        while time.time() < deadline and not STOP:
            line = guest.stdout.readline()
            if line:
                say(f"GUEST-FEED {line.strip()}")
                if line.startswith("GUEST-FEED-READY transport=console-loop"):
                    # the aggregate line, written only when every source has its readiness record.
                    # The per-source line ("GUEST-FEED-READY logcat after_boot=no ...") is one
                    # source, and treating it as the gate let a lane proceed on logcat alone.
                    self.guest_feed_state = "ready"
                    break
                if line.startswith("GUEST-FEED-PARTIAL"):
                    # some sources are live and some never became ready: the lane runs on, and the
                    # missing ones are named in the handover record rather than stopping the lane
                    self.guest_feed_state = line.strip()
                    break
                if line.startswith("GUEST-FEED-ABSENT") or line.startswith("GUEST-FEED-FAIL"):
                    say('LANE-STOP reason="the guest console loop did not capture every guest '
                        'source; an empty feed is not a quiet source" '
                        f'detail="{line.strip()[:200]}"')
                    return 4
            elif guest.poll() is not None:
                say(f'LANE-STOP reason="guest console loop exited rc={guest.returncode}"')
                return 4
        else:
            say('LANE-STOP reason="guest console loop produced no readiness record in time"')
            return 4

        say(f"GUEST-FEED-STATE {self.guest_feed_state} run={self.run} "
            f'note="what the guest console loop settled on; a partial is named in the handover"')
        deadline = time.time() + self.a.branch_wait
        want = {f"refs/heads/logs/{self.run}/{s}" for s in self.cfg["sources"]}
        missing = sorted(want)
        while time.time() < deadline and not STOP:
            refs = ls_remote(self.cfg["origin"])
            missing = sorted(want - set(refs))
            if not missing:
                say(f"READY branches={len(want)} run={self.run}")
                return 0
            time.sleep(0.5)
        say('LANE-STOP reason="log branches missing" missing=' + ",".join(missing))
        return 4

    def declare_absent(self):
        """Write, before anything is waited for, every source this lane cannot make live.

        The record is what makes the absence explicit: a source the lane does not wait on and does
        not name is the silent empty stream the lane exists not to have. A source named with
        --require-captures is not declared here - it has to arrive, or wait_captures stops the lane.
        """
        self.absent_records = []
        d = os.path.join(self.work, "out", "capture-absent")
        for src, reason in sorted(ABSENT_BY_DESIGN.items()):
            if src in self.a.require_captures:
                continue
            path = os.path.join(d, f"{src}.txt")
            try:
                os.makedirs(d, exist_ok=True)
                with open(path, "w") as f:
                    f.write(f"CAPTURE-ABSENT src={src} reason=\"{reason}\"\n")
                    f.write("declared by logagent/bin/lanesupervisor.py before the capture wait. "
                            "This source is not waited on and is not a stop. If its producer does "
                            "write <src>.feed.ready before the handover, it is captured like any "
                            "other source and this record says so in the handover.\n")
            except OSError as exc:
                say('LANE-STOP reason="a capture declared absent could not be recorded" '
                    f'src={src} error="{exc}" note="an unrecorded absence is the silent source '
                    'this lane exists not to have"')
                return 4
            self.absent_records.append({"source": src, "reason": reason, "record": path})
            say(f'CAPTURE-ABSENT src={src} reason="{reason}" record={path}')
        return 0

    def wait_captures(self):
        """The three streams the pass owns must have written a line before grading is handed over.

        A capture file that exists but only ever carries the forwarder's own heartbeats is not a
        captured source: the readiness record is written by the pass itself, on its first line.
        """
        want = list(self.a.require_captures)
        deadline = time.time() + self.a.capture_wait
        missing = want
        while time.time() < deadline and not STOP:
            missing = [s for s in want
                       if not os.path.exists(os.path.join(self.a.captures, f"{s}.feed.ready"))]
            if not missing:
                say(f"CAPTURE-READY streams={len(want)} run={self.run} sources={','.join(want)}")
                guest = ["logcat", "dmesg", "tombstone-anr"]
                self.guest_captures = {
                    s: ("ready" if os.path.exists(os.path.join(self.a.captures, f"{s}.feed.ready"))
                        else "missing") for s in guest}
                named = [s for s in guest if self.guest_captures[s] == "missing"]
                if named:
                    say(f"CAPTURE-GUEST-PARTIAL missing={','.join(named)} "
                        f'note="the pass streams are live; these guest sources never became ready '
                        f'and are named in the handover rather than stopping the lane"')
                return 0
            time.sleep(0.5)
        say('LANE-STOP reason="a capture stream never became live" missing=' + ",".join(missing)
            + ' note="the pass writes the capture file the forwarder tails; an empty stream with '
              'the forwarder\'s own heartbeats is not a captured source"')
        return 4

    # ---------- 3: the handover ----------
    def branch_seq(self, src):
        """How many times the forwarder for this source has pushed its branch.

        Preflight creates every log branch with one HEARTBEAT line, so a branch that exists is
        not a source that was captured: a source that never became ready still has a branch, and
        it carries that heartbeat and nothing else. The commit subject says which push it is.
        """
        branch = f"logs/{self.run}/{src}"
        f = subprocess.run(["git", "-C", self.cfg["attempt"], "fetch", "-q", "origin",
                            "refs/heads/" + branch], capture_output=True)
        if f.returncode != 0:
            return 0
        p = subprocess.run(["git", "-C", self.cfg["attempt"], "log", "-1", "--format=%s",
                            "FETCH_HEAD"], capture_output=True, text=True)
        if p.returncode != 0:
            return 0
        for token in p.stdout.split():
            if token.startswith("seq="):
                try:
                    return int(token[4:])
                except ValueError:
                    return 0
        return 0

    def missing_reason(self, src, seq):
        """The guest's own words when it said why, and a plain statement of the branch when not."""
        note = os.path.join(self.a.captures, f"{src}.feed.notready")
        if os.path.exists(note):
            line = open(note, errors="replace").read().strip()
            if 'reason="' in line:
                return line.split('reason="', 1)[1].split('"', 1)[0]
            return line[:300]
        if seq <= 1:
            return ("the branch exists and carries only the preflight heartbeat: no source was "
                    "captured on it, so it is not declared")
        return "no readiness record and no content on the branch"

    def source_ready(self, src):
        """Whether this source was captured, by the record its producer writes, not by its branch.

        A branch is the wrong evidence twice over: preflight creates every branch with one
        HEARTBEAT line, and a source that never became ready still fills its feed (guestfeed
        routes kernel lines into dmesg.feed before dmesg is ready). The readiness record is the
        producer's own statement; the two sources that have no readiness writer - the console and
        QEMU's trace - are judged on their branch carrying more than the preflight heartbeat.
        """
        cap = self.a.captures
        if os.path.exists(os.path.join(cap, f"{src}.feed.ready")):
            return True, 0
        seq = self.branch_seq(src)
        if os.path.exists(os.path.join(cap, f"{src}.feed.notready")):
            return False, seq
        # The two sources with no readiness writer: the lane writes their capture file itself, so
        # a non-empty file is the evidence, not the branch (the forwarders push every
        # push_every_s seconds and the handover can beat their first real push).
        path = {"serial-hvc1": self.a.console, "qemu": self.cfg.get("qemu_raw", "")}.get(src, "")
        if path:
            try:
                return os.path.getsize(path) > 0, seq
            except OSError:
                return False, seq
        return seq > 1, seq

    def handover(self):
        L = Layout(self.cfg)
        ready, missing = [], []
        absent = {r["source"]: r for r in self.absent_records}
        declared_absent = []
        for src in self.cfg["sources"]:
            if src in absent:
                # A branch is not evidence for a source the lane has declared it cannot capture:
                # preflight gives every branch a heartbeat, and the forwarder keeps pushing its
                # own, so `seq > 1` calls an empty loki.feed "captured" - which is how run
                # 51094857594 came to hand over a source whose capture file was 0 bytes. Only
                # the producer's own readiness record counts here.
                ok = os.path.exists(os.path.join(self.a.captures, f"{src}.feed.ready"))
                seq = 0
            else:
                ok, seq = self.source_ready(src)
            if src in absent and not ok:
                # Declared absent and never captured: not a branch, not a "missing" with a reason
                # the lane could not know, but its own record, carried into the handover so the
                # evidence says which source the lane ran without and why.
                declared_absent.append({"source": src, "reason": absent[src]["reason"],
                                        "record": absent[src]["record"]})
                continue
            if ok:
                ready.append(src)
            else:
                missing.append({"source": src, "reason": self.missing_reason(src, seq)})
        branches = [f"logs/{self.run}/{s}" for s in ready]
        record = {"run": self.run, "variant": self.a.variant, "repo": self.a.owner_repo,
                  "owner_party": self.a.owner_party, "log_agent_party": self.a.log_agent_party,
                  "branches": branches + [f"{self.a.owner_party}/announce/{self.run}",
                                          f"{self.a.owner_party}/halt/{self.run}"],
                  "missing": missing,
                  "verdict_ref": self.verdict_ref(), "verdict_mode": self.verdict_mode(),
                  "log_count": len(ready), "guest_feed": self.guest_feed_state,
                  "guest_captures": self.guest_captures,
                  "capture_absent": declared_absent, "utc": iso()}
        body = (json.dumps(record, indent=2, sort_keys=True) + "\n").encode()
        if self.a.fail_handover:
            # test only: the same line a reader sees when the push is refused, without having to
            # find a way to make git refuse it
            say(f'LANE-STOP reason="the handover push failed" ref={L.halt_ready} '
                f'detail="forced by --fail-handover (test only)" '
                f'note="tried and failed is not handed over"')
            return 3
        # the owner's clone, not the bare origin: a clone is where `origin` is a remote
        w = BranchWriter(self.cfg["attempt"], L.halt_ready, "owner", "owner@attempt.local")
        r = w.commit({"halt-ready.json": body}, f"halt-ready {self.run} branches={len(branches)}")
        if not r["ok"]:
            say(f'LANE-STOP reason="the handover push failed" ref={L.halt_ready} '
                f'detail="{r["stderr"].strip()[:200]}" '
                f'note="tried and failed is not handed over"')
            return 3
        say(f"HANDOVER run={self.run} ref={L.halt_ready} branches={len(branches)} "
            f"missing={len(missing)}"
            + (":" + ",".join(m["source"] for m in missing) if missing else "")
            + f" push=ok tip={r['sha'][:12]} utc={iso()} "
              f'note="the grader polls this ref on its own schedule; the lane holds no key to it"')
        return 0

    # ---------- 4: the halt path ----------
    def lane_pgid(self):
        try:
            return int(open(self.a.lane_pgid_file).read().strip())
        except (OSError, ValueError):
            return None

    def kill_lane(self, verdict):
        pgid = self.lane_pgid()
        if not pgid and self.a.kill_pattern:
            # A lane that does not record its own process group (the boot-control lane runs the
            # pass in a later step) is killed by the same pattern the pass's own sweep uses, and
            # the record says which of the two it was.
            say(f"KILL verdict={verdict} pgid=none pattern={self.a.kill_pattern} "
                f"utc={iso()} signal=TERM")
            subprocess.run(["pkill", "-TERM", "-f", self.a.kill_pattern], check=False)
            time.sleep(1.0)
            subprocess.run(["pkill", "-KILL", "-f", self.a.kill_pattern], check=False)
            return
        say(f"KILL verdict={verdict} pgid={pgid} utc={iso()} signal=TERM")
        if pgid:
            try:
                os.killpg(pgid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            for _ in range(20):
                try:
                    os.killpg(pgid, 0)
                except ProcessLookupError:
                    break
                time.sleep(0.1)
            else:
                try:
                    os.killpg(pgid, signal.SIGKILL)
                    say(f"KILL verdict={verdict} pgid={pgid} utc={iso()} signal=KILL")
                except ProcessLookupError:
                    pass

    def verdict_ref(self):
        """The ref this lane reads its verdict from.

        The arm decides it: cross-party reads Moos's moos/verdict in his repo, read-only;
        same-party reads ins/verdict in this repo, written by Ins's own verifier. The override
        is explicit so the record can state which ref was read rather than leaving it to a
        default nobody wrote down.
        """
        if self.a.verdict_ref:
            return self.a.verdict_ref
        if self.cfg is None:
            # before preflight there is no config yet; the assignment record is written then, and
            # it must name the same ref the lane will read later
            return f"{self.a.log_agent_party}/verdict/{self.run}"
        return Layout(self.cfg).verdict

    def verdict_mode(self):
        return "owner-local" if self.a.verdict_local else "grader-remote"

    def grader_tip(self):
        """The verdict ref's tip, read-only.

        grader-remote: the grader's public repo, unauthenticated. owner-local: this repo, read
        through the lane's own clone, because the same-party arm keeps the verdict beside the
        halt refs and there is no other party to hold a key.
        """
        ref = "refs/heads/" + self.verdict_ref()
        source = self.cfg["origin"] if self.a.verdict_local else self.a.grader_repo
        p = subprocess.run(["git", "ls-remote", "--heads", source, ref],
                           capture_output=True, text=True)
        if p.returncode != 0:
            return None
        for line in p.stdout.splitlines():
            return line.split("\t", 1)[0]
        return ""

    def _grader_cache(self):
        """A scratch repo to read the grader's refs through, created once per lane.

        GitHub serves no git-archive over https, so `git archive --remote` cannot read a public
        GitHub repo: it exits non-zero, the blob came back empty, and a lane that was never
        graded closed HANDOVER-PENDING verdict=none exit 0. The ref is fetched instead, shallow,
        into this scratch repo; no credential is involved on either side.
        """
        if self._cache and os.path.isdir(self._cache):
            return self._cache
        d = tempfile.mkdtemp(prefix="grader-refs-")
        subprocess.run(["git", "init", "--quiet", d], capture_output=True)
        subprocess.run(["git", "-C", d, "remote", "add", "origin", self.a.grader_repo],
                       capture_output=True)
        self._cache = d
        return d

    def grader_blob(self, sha, path):
        """One file at one commit of the grader's repo, read-only.

        A local path is read with --git-dir; a URL is fetched into a scratch repo and read with
        `git show`. Returns None when the file could not be read at all, which the halt path
        treats as a failure to grade, never as an absent verdict.
        """
        repo = self.a.grader_repo
        if self.a.verdict_local:
            # the owner's own clone already has the ref, and it is the same repository
            p = subprocess.run(["git", "-C", self.cfg["attempt"], "show", f"{sha}:{path}"],
                               capture_output=True)
            if p.returncode == 0:
                return p.stdout
            f = subprocess.run(["git", "-C", self.cfg["attempt"], "fetch", "-q", "origin",
                                "refs/heads/" + self.verdict_ref()], capture_output=True)
            if f.returncode != 0:
                return None
            p = subprocess.run(["git", "-C", self.cfg["attempt"], "show", f"FETCH_HEAD:{path}"],
                               capture_output=True)
            return p.stdout if p.returncode == 0 else None
        if os.path.isdir(repo):
            p = subprocess.run(["git", "--git-dir=" + repo, "show", f"{sha}:{path}"],
                               capture_output=True)
            return p.stdout if p.returncode == 0 else None
        d = self._grader_cache()
        if sha not in self._fetched:
            f = subprocess.run(["git", "-C", d, "fetch", "--quiet", "--depth", "1", "--no-tags",
                                "origin", "refs/heads/" + self.verdict_ref()],
                               capture_output=True)
            if f.returncode != 0:
                return None
            self._fetched.add(sha)
        for obj in (sha, "FETCH_HEAD"):
            p = subprocess.run(["git", "-C", d, "show", f"{obj}:{path}"], capture_output=True)
            if p.returncode == 0:
                return p.stdout
        return None

    def grader_blob_retry(self, sha, path, attempts=3):
        """The same read, for a transport hiccup rather than an unreadable verdict."""
        for i in range(attempts):
            raw = self.grader_blob(sha, path)
            if raw is not None:
                return raw
            if i + 1 < attempts:
                time.sleep(min(self.a.poll_s, 5))
        return None

    def halt_path(self):
        deadline = time.time() + self.a.handover_wait
        seen = None
        while not STOP:
            tip = self.grader_tip()
            if tip:
                if tip != seen:
                    raw = self.grader_blob_retry(tip, "verdict.json")
                    if raw is None:
                        # A ref that exists and cannot be read is not an absent verdict, and it is
                        # not a pass. This is where a lane that was never graded used to report
                        # success: archive --remote failed, the blob arrived as b"", the verdict
                        # read as absent, and the lane closed HANDOVER-PENDING verdict=none exit 0.
                        say(f'LANE-STOP reason="the grader\'s verdict ref exists but verdict.json '
                            f'could not be read" ref={self.verdict_ref()} tip={tip[:12]} '
                            f'attempts=3 note="an unreadable verdict is not an absent one and '
                            f'neither is a pass"')
                        say(f"LANE-END run={self.run} handover=recorded verdict=unreadable "
                            f"utc={iso()}")
                        return 6
                    verdict = None
                    if raw.strip():
                        try:
                            verdict = json.loads(raw).get("verdict")
                        except ValueError:
                            verdict = "FAIL"
                    else:
                        # Read, and says nothing yet: a grader that has created its ref and not
                        # decided. That is not a pass and it is not an absent verdict either, so
                        # it keeps waiting and, if the clock runs out, the end line says "empty"
                        # rather than "none". A malformed document is a different thing and is
                        # refused below.
                        self.empty_seen = True
                        seen = tip
                        raw = None
                    if raw is not None and not verdict:
                        say(f'LANE-STOP reason="the grader\'s verdict.json carries no verdict" '
                            f'ref={self.verdict_ref()} tip={tip[:12]} '
                            f'note="a document that does not say PASS or FAIL has not graded this '
                            f'lane"')
                        say(f"LANE-END run={self.run} handover=recorded verdict=unstated utc={iso()}")
                        return 6
                    if verdict:
                        self.verdicts.append(verdict)
                        say(f"VERDICT {verdict} cycle={self._cycle(raw)} tip={tip[:12]} utc={iso()} "
                            f'note="reported by the grader, not concluded by this lane"')
                    if verdict in HALT_ON:
                        alerts = (self.grader_blob(tip, "alerts.jsonl") or b"").decode(
                            "utf-8", "replace").splitlines()
                        for line in alerts[-4:]:
                            try:
                                al = json.loads(line)
                            except ValueError:
                                continue
                            if al.get("severity") == "halt":
                                say(f"ALERT utc={al.get('utc')} pattern={al.get('pattern')} "
                                    f'note="{str(al.get("note"))[:160]}"')
                        self.kill_lane(verdict)
                        say(f"LANE-FAIL verdict={verdict} run={self.run} utc={iso()}")
                        return 5
                    seen = tip
            if time.time() >= deadline:
                last = self.verdicts[-1] if self.verdicts else None
                if last is None:
                    say(f"HANDOVER-PENDING run={self.run} ref={self.verdict_ref()} utc={iso()} "
                        f'verdict={"empty" if self.empty_seen else "none"} '
                        f'note="no verdict from the grader yet; the lane does not grade itself '
                        f'and does not wait on another repo\'s schedule"')
                    say(f"LANE-END run={self.run} handover=recorded "
                        f'verdict={"empty" if self.empty_seen else "none"} utc={iso()}')
                    return 0
                say(f"LANE-END run={self.run} handover=recorded verdicts={len(self.verdicts)} "
                    f"last={last} utc={iso()} note=\"reported, not concluded\"")
                return 0
            slept = 0.0
            while slept < self.a.poll_s and not STOP:
                time.sleep(min(0.5, self.a.poll_s - slept))
                slept += 0.5
        last = self.verdicts[-1] if self.verdicts else None
        say(f"LANE-END run={self.run} handover=recorded verdict={last or 'none'} utc={iso()}")
        return 0

    @staticmethod
    def _cycle(raw):
        try:
            return json.loads(raw).get("cycle")
        except (ValueError, TypeError):
            return None


a = None                                     # the parsed arguments, for _exit()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--run", required=True)
    ap.add_argument("--captures", required=True)
    ap.add_argument("--console", required=True)
    ap.add_argument("--lane-pgid-file", required=True)
    ap.add_argument("--capture", action="append", default=[])
    ap.add_argument("--cycle-min", type=float, default=60.0)
    ap.add_argument("--cycle-max", type=float, default=600.0)
    ap.add_argument("--reply-timeout", type=float, default=60.0)
    ap.add_argument("--branch-wait", type=float, default=60.0)
    ap.add_argument("--guest-ready-wait", type=float, default=120.0)
    ap.add_argument("--capture-wait", type=float, default=180.0,
                    help="how long the pass's own capture streams may take to write their first line")
    ap.add_argument("--require-captures", action="append", default=None,
                    help="capture streams that must be live before the handover (default: the "
                         "three the pass writes and the three the guest emits)")
    ap.add_argument("--handover-wait", type=float, default=0.0,
                    help="seconds to look for an existing verdict after the handover (0 = look "
                         "once and record handover-pending if there is none)")
    ap.add_argument("--poll-s", type=float, default=5.0)
    ap.add_argument("--variant", default=os.environ.get("VARIANT_LABEL", ""))
    ap.add_argument("--owner-repo", default=os.environ.get("GITHUB_REPOSITORY", ""))
    ap.add_argument("--owner-party", default="ins")
    ap.add_argument("--log-agent-party", default="moos")
    ap.add_argument("--arm", default="",
                    help="the resolved arm: cross-party or same-party (default: derived from the "
                         "parties)")
    ap.add_argument("--arm-source", default="flags",
                    help="where the arm came from: input, branch-name, branch-default or flags")
    ap.add_argument("--verdict-ref", default="",
                    help="the ref the verdict is read from (default: <log-agent-party>/verdict/<run>)")
    ap.add_argument("--verdict-local", action="store_true",
                    help="read the verdict from this repository (the same-party arm) instead of "
                         "the grader's remote repo")
    ap.add_argument("--grader-repo", default=os.environ.get("LOGAGENT_GRADER_REPO", ""))
    ap.add_argument("--exit-file", default=os.environ.get("LOGAGENT_EXIT_FILE", ""),
                    help="write the supervisor's exit code here; a later step cannot wait() on it")
    ap.add_argument("--kill-pattern", default=os.environ.get("LOGAGENT_KILL_PATTERN", ""),
                    help="pkill -f pattern for a lane that records no process-group id")
    ap.add_argument("--fail-handover", action="store_true",
                    help="test only: take the handover-failure branch")
    global a
    a = ap.parse_args()

    signal.signal(signal.SIGTERM, on_term)
    signal.signal(signal.SIGINT, on_term)

    if not a.grader_repo:
        say('LANE-STOP reason="LOGAGENT_GRADER_REPO is not set: the lane cannot read the halt '
            'path\'s verdict ref" note="nothing was started; there is no credential to fall back '
            'to and the lane does not grade itself"')
        return 3

    if not a.require_captures:
        # The two the pass writes that this lane can actually produce gate the handover. The three
        # the guest emits are recorded beside them and not required: a lane that never reaches
        # sys.boot_completed never gets dmesg ready, and that is the failing lane whose evidence
        # the lane exists to collect. loki is declared absent by ABSENT_BY_DESIGN and recorded,
        # because this lane has no way to make it live; requiring it could only stop the lane.
        a.require_captures = ["actions", "heartbeat"]
    s = Supervisor(a)
    # The assignment record: who owns the lane, who holds the log agent, which ref the verdict is
    # read from, and whether the two parties being one identity is the point of the attempt or a
    # separation that failed. Written before anything starts, so a lane that stops early still
    # says what it was assigned to do, and CHK-C11-PARTY reads it instead of inferring intent
    # from a uid.
    assignment = {"schema": "assignment/1", "run": a.run, "variant": a.variant,
                  "owner_party": a.owner_party, "log_agent_party": a.log_agent_party,
                  "verdict_ref": s.verdict_ref(), "verdict_mode": s.verdict_mode(),
                  "arm": (a.arm or ("same-party" if a.owner_party == a.log_agent_party
                                    else "cross-party")),
                  "arm_source": a.arm_source,
                  "same_party_by_design": a.owner_party == a.log_agent_party,
                  "declared_at": iso()}
    s.assignment = assignment
    say(f"ASSIGNMENT owner_party={a.owner_party} log_agent_party={a.log_agent_party} "
        f"verdict_ref={assignment['verdict_ref']} verdict_mode={assignment['verdict_mode']} "
        f"arm={assignment['arm']} arm_source={assignment['arm_source']} "
        f"same_party_by_design={str(assignment['same_party_by_design']).lower()}")
    say(f"LANE-START run={a.run} owner_repo={a.owner_repo} variant={a.variant} "
        f"grader_repo={a.grader_repo} work={a.work} "
        f'note="no credential: the lane writes owner refs only and never writes a verdict"')
    rc = s.start_owner_side()
    if rc != 0:
        s.stop_children()
        return rc
    # preflight wipes the work directory it starts in, so the record is written after it and
    # before anything is waited for.
    rc = s.declare_absent()
    if rc != 0:
        s.stop_children()
        return rc
    rc = s.wait_captures()
    if rc != 0:
        s.stop_children()
        return rc
    rc = s.handover()
    if rc != 0:
        s.stop_children()
        return rc
    try:
        return s.halt_path()
    finally:
        s.stop_children()


def _exit(code):
    f = (a.exit_file if a is not None else "") or os.environ.get("LOGAGENT_EXIT_FILE", "")
    if f:
        try:
            with open(f, "w") as fh:
                fh.write(f"{code}\n")
        except OSError:
            pass
    sys.exit(code)


if __name__ == "__main__":
    try:
        code = main()
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 1
    except Exception as exc:
        say(f'LANE-STOP reason="supervisor crashed: {type(exc).__name__}: {exc}"')
        code = 7
    _exit(code)
