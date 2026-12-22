#!/usr/bin/env python3
"""Owner-side harness: runs the lane, announces every action through the
wrapper, polls the verdict branch every 2 s, and halts mechanically on
FAIL / STALLED_PIPE / LOG_BRANCH_STALLED before writing any notification.
"""
import argparse
import json
import os
import signal
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gitutil import (BranchWriter, fetch_to_ref, iso, ls_remote, mono, read_blob,
                     remote_ref, run)

HERE = os.path.dirname(os.path.abspath(__file__))
HALT_ON = {"FAIL", "STALLED_PIPE", "LOG_BRANCH_STALLED"}


def parse_utc(s):
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc)


def secs(a, b):
    return round((parse_utc(b) - parse_utc(a)).total_seconds(), 3)


def append_jsonl(path, obj):
    with open(path, "a") as f:
        f.write(json.dumps(obj, sort_keys=True) + "\n")
        f.flush()
        os.fsync(f.fileno())


class Harness:
    def __init__(self, work, out):
        self.work = work
        self.out = out
        self.cfg = json.load(open(os.path.join(work, "config.json")))
        self.run_id = self.cfg["run"]
        self.procs = {}
        self.lane = None
        self.halted = False
        self.halt = None
        self.halt_count = 0
        self.verdicts = []
        self.stop = False
        self.last_tip = None
        self.thread = None
        self.ack_results = []
        self.executed = []
        self.stop_captures = True
        self.last_verdict_sig = None

    # ---------- processes ----------
    def spawn(self, name, script, extra, session=False):
        log = open(os.path.join(self.out, f"{name}.log"), "ab")
        p = subprocess.Popen([sys.executable, os.path.join(HERE, script)] + extra,
                             stdout=log, stderr=subprocess.STDOUT,
                             start_new_session=session, cwd=self.work)
        self.procs[name] = p
        return p

    def start_producers(self):
        for src in self.cfg["sources"]:
            extra = ["--work", self.work, "--run", self.run_id, "--source", src,
                     "--heartbeat-s", str(self.cfg["heartbeat_s"]),
                     "--push-every-s", str(self.cfg["push_every_s"])]
            if src in ("actions", "heartbeat"):
                tail = os.path.join(self.cfg["in_dir"], f"{src}.jsonl")
                open(tail, "a").close()
                extra += ["--tail", tail]
            self.spawn(f"producer-{src}", "producer.py", extra)

    def start_lane(self):
        if self.lane and self.lane.poll() is None:
            return
        self.spawn("lane", "lane.py", ["--work", self.work], session=True)
        self.lane = self.procs["lane"]
        for _ in range(50):
            if os.path.exists(self.cfg["lane_pgid_file"]):
                break
            time.sleep(0.1)

    def start_logagent(self, force=None):
        extra = ["--work", self.work]
        if force:
            extra += ["--force-verdict", force]
        return self.spawn("logagent", "logagent.py", extra)

    def start_ackmeas(self):
        return self.spawn("ackmeas", "ackmeas.py", ["--work", self.work])

    # ---------- verdict poller ----------
    def poll_verdicts(self):
        branch = f"verdict/{self.run_id}"
        seen = None
        while not self.stop:
            refs = ls_remote(self.cfg["origin"], ["refs/heads/" + branch])
            tip = refs.get("refs/heads/" + branch)
            if tip and tip != seen:
                sha = fetch_to_ref(self.cfg["poll_repo"], branch, remote_ref(branch))
                if sha:
                    v = read_blob(self.cfg["poll_repo"], sha, "verdict.json")
                    a = read_blob(self.cfg["poll_repo"], sha, "alerts.jsonl") or b""
                    entry = {"seen_utc": iso(), "tip": sha}
                    if v and v.strip():
                        try:
                            entry["verdict"] = json.loads(v)
                        except ValueError:
                            entry["verdict"] = {"verdict": "FAIL", "checks": ["unparseable verdict.json"]}
                    alerts = []
                    for ln in a.decode().splitlines():
                        try:
                            alerts.append(json.loads(ln))
                        except ValueError:
                            pass
                    entry["alerts"] = alerts
                    entry["local_seq"] = self.local_seq()
                    # an alert-only commit re-serves the previous verdict.json; do not
                    # record the same verdict twice
                    sig = None
                    if entry.get("verdict"):
                        sig = (entry["verdict"].get("cycle"), entry["verdict"].get("utc"),
                               entry["verdict"].get("verdict"))
                    dup = sig is not None and sig == self.last_verdict_sig
                    if sig is not None:
                        self.last_verdict_sig = sig
                    self.verdicts.append(entry)
                    if dup:
                        seen = sha
                        time.sleep(2.0)
                        continue
                    append_jsonl(os.path.join(self.out, "verdict-history.jsonl"),
                                 {"seen_utc": entry["seen_utc"], "tip": sha,
                                  "verdict_utc": (entry.get("verdict") or {}).get("utc"),
                                  "verdict": (entry.get("verdict") or {}).get("verdict"),
                                  "cycle": (entry.get("verdict") or {}).get("cycle"),
                                  "checks": (entry.get("verdict") or {}).get("checks"),
                                  "log_branches": (entry.get("verdict") or {}).get("log_branches"),
                                  "announce_branch": (entry.get("verdict") or {}).get("announce_branch"),
                                  "local_seq": entry["local_seq"]})
                    seen = sha
                    self.last_tip = sha
                    vd = (entry.get("verdict") or {}).get("verdict")
                    if vd in HALT_ON and not self.halted:
                        self.halt_now(vd, "verdict " + vd, alert_utc=self.alert_utc_of(vd, alerts))
                    else:
                        for al in alerts:
                            if al.get("severity") == "halt" and not self.halted:
                                pat = al.get("pattern", "alert")
                                vd_name = pat[len("VERDICT_"):] if pat.startswith("VERDICT_") else pat
                                self.halt_now(vd_name, "halt-severity alert",
                                              alert_utc=al.get("utc"))
                                break
            time.sleep(2.0)

    def alert_utc_of(self, verdict, alerts):
        for al in reversed(alerts):
            if al.get("severity") == "halt" and (
                    al.get("pattern", "").endswith(verdict) or al.get("pattern") == f"VERDICT_{verdict}"):
                return al.get("utc")
        for al in reversed(alerts):
            if al.get("severity") == "halt":
                return al.get("utc")
        return None

    def local_seq(self):
        out = {}
        for src in self.cfg["sources"]:
            p = os.path.join(self.cfg["log_dir"], f"{src}.log")
            try:
                lines = open(p, errors="replace").read().splitlines()
                out[src] = int(lines[-1].split("seq=")[1].split()[0]) if lines else 0
            except (OSError, IndexError, ValueError):
                out[src] = None
        return out

    def halt_now(self, verdict, reason, alert_utc=None):
        if self.halted:
            return
        self.halted = True
        self.halt_count += 1
        decision = iso()
        killed = False
        if self.lane and self.lane.poll() is None:
            try:
                os.killpg(self.lane.pid, signal.SIGTERM)
                killed = True
            except ProcessLookupError:
                pass
            for _ in range(20):
                if self.lane.poll() is not None:
                    break
                time.sleep(0.05)
            if self.lane.poll() is None:
                try:
                    os.killpg(self.lane.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            self.lane.wait()
        halt_utc = iso()
        if self.stop_captures:
            for name, p in list(self.procs.items()):
                if name.startswith("producer") and p.poll() is None:
                    p.terminate()
        rec = {"halt_utc": halt_utc, "decision_utc": decision, "verdict": verdict,
               "reason": reason, "alert_utc": alert_utc,
               "halt_latency_s": secs(alert_utc, halt_utc) if alert_utc else None,
               "verdict_tip": self.last_tip, "lane_killed": killed,
               "chat_in_path": False, "human_in_path": False}
        self.halt = rec
        # notification strictly after the halt, and it gates nothing
        note = {"utc": iso(), "kind": "notify", "after_halt_utc": halt_utc,
                "text": f"lane halted: {verdict}"}
        append_jsonl(os.path.join(self.out, "notifications.jsonl"), note)
        rec["notification_utc"] = note["utc"]
        append_jsonl(os.path.join(self.out, "halts.jsonl"), rec)
        print(f"HALT {json.dumps(rec, sort_keys=True)}", flush=True)

    def reset_halt(self):
        self.halted = False
        self.halt = None

    # ---------- scenarios ----------
    def wait_fresh(self, timeout=25):
        t0 = time.time()
        while time.time() - t0 < timeout:
            refs = ls_remote(self.cfg["origin"])
            n = sum(1 for r in refs if r.startswith(f"refs/heads/logs/{self.run_id}/"))
            if n == len(self.cfg["sources"]):
                return True
            time.sleep(0.5)
        return False

    def announce(self, aid, cmd, reason="", expect_source="actions", expect_pattern=None, window=30):
        pattern = expect_pattern or f"ACTION id={aid}"
        p = subprocess.run([sys.executable, os.path.join(HERE, "announce_exec.py"),
                            "--work", self.work, "--action-id", aid, "--reason", reason,
                            "--expect-source", expect_source, "--expect-pattern", pattern,
                            "--window", str(window), "--"] + cmd,
                           capture_output=True, text=True)
        rec = {"action_id": aid, "rc": p.returncode, "stdout": p.stdout.strip(),
               "stderr": p.stderr.strip(), "utc": iso()}
        append_jsonl(os.path.join(self.out, "announce-results.jsonl"), rec)
        return rec

    def sample_local(self):
        while not self.stop:
            with open(os.path.join(self.out, "local-seq.jsonl"), "a") as f:
                f.write(json.dumps({"utc": iso(), "seq": self.local_seq()}) + "\n")
            time.sleep(0.5)

    def boot(self):
        self.start_producers()
        threading.Thread(target=self.sample_local, daemon=True).start()
        if not self.wait_fresh():
            print("WARN branches not all present", flush=True)
        time.sleep(2)
        self.start_lane()
        self.start_ackmeas()
        self.start_logagent()
        self.thread = threading.Thread(target=self.poll_verdicts, daemon=True)
        self.thread.start()

    def teardown(self):
        self.stop = True
        for name, p in list(self.procs.items()):
            if p.poll() is None:
                p.terminate()
        time.sleep(1.0)
        for name, p in list(self.procs.items()):
            if p.poll() is None:
                p.kill()

    # run-a: 22 announces, cycles, then a real FAIL with nobody in the path
    def scenario_main(self, n=21, interval=1.8):
        self.boot()
        t0 = time.time()
        for i in range(1, n + 1):
            if self.halted:
                break
            aid = f"A-{i:04d}"
            rec = self.announce(aid, ["/bin/sh", "-c",
                                      f"echo ran > {self.work}/executed/{aid}.mark"],
                                reason=f"STEP-06 synthetic action {i}")
            self.ack_results.append(rec)
            time.sleep(interval)
        # let the cycles cover the announce window, then kill one capture
        deadline = time.time() + 5
        while time.time() < deadline and not self.halted:
            time.sleep(0.5)
        killed_utc = iso()
        p = self.procs.get("producer-dmesg")
        if p and p.poll() is None:
            p.terminate()
        append_jsonl(os.path.join(self.out, "induced-fail.jsonl"),
                     {"utc": killed_utc, "action": "SIGTERM producer-dmesg (capture death)",
                      "expected": "verdict FAIL, owner halts with nobody in the path"})
        deadline = time.time() + 75
        while time.time() < deadline and not self.halted:
            time.sleep(0.5)
        # let the poller pick up the verdict that follows the halt alert
        time.sleep(4)
        self.teardown()
        return {"announces": len(self.ack_results), "halted": self.halted, "halt": self.halt}

    # run-b: NO_LOG refusal
    def scenario_nolog(self):
        self.start_producers()
        threading.Thread(target=self.sample_local, daemon=True).start()
        self.wait_fresh()
        time.sleep(2)
        self.start_lane()
        time.sleep(6)
        p = self.procs.get("producer-qemu")
        if p and p.poll() is None:
            p.terminate()
        append_jsonl(os.path.join(self.out, "induced-nolog.jsonl"),
                     {"utc": iso(), "action": "SIGTERM producer-qemu, wait 17 s, announce"})
        time.sleep(17)
        before = self.local_announce_lines()
        rec = self.announce("A-NOLOG", ["/bin/sh", "-c",
                                        f"echo ran > {self.work}/executed/A-NOLOG.mark"],
                            reason="NO_LOG proof: heartbeat stopped before the announce")
        after = self.local_announce_lines()
        mark = os.path.exists(os.path.join(self.work, "executed", "A-NOLOG.mark"))
        res = {"announce_rc": rec["rc"], "stdout": rec["stdout"],
               "command_executed": mark,
               "announce_lines_before": before, "announce_lines_after": after}
        append_jsonl(os.path.join(self.out, "nolog-result.jsonl"), res)
        self.start_logagent()
        self.thread = threading.Thread(target=self.poll_verdicts, daemon=True)
        self.thread.start()
        deadline = time.time() + 60
        while time.time() < deadline and not self.halted:
            time.sleep(0.5)
        time.sleep(1)
        self.teardown()
        res["halted"] = self.halted
        return res

    def local_announce_lines(self):
        p = os.path.join(self.cfg["attempt"], "announce.jsonl")
        try:
            return len(open(p).read().splitlines())
        except OSError:
            return 0

    # run-c: deliberate violations, one per check
    def scenario_violations(self):
        self.stop_captures = False
        self.boot()
        time.sleep(5)
        results = []
        # 1. second writer on the announce branch (log agent identity writing the owner's file)
        p = os.path.join(self.cfg["attempt"], "announce.jsonl")
        with open(p, "a") as f:
            f.write(json.dumps({"action_id": "A-EVIL", "actor": "moos",
                                "announce_utc": iso(), "announce_mono": mono(),
                                "exact_command": "true", "expected_effect": {},
                                "reason": "second-writer test"}) + "\n")
        data = open(p, "rb").read()
        w = BranchWriter(self.cfg["attempt"], f"announce/{self.run_id}",
                         "logagent", "logagent@verifier.local")
        r = w.commit({"announce.jsonl": data}, "second writer writes announce.jsonl")
        results.append({"violation": "second-writer", "blocked": not r["ok"],
                        "message": r["stderr"].strip()})
        # 2. force-push attempt on a log branch
        results.append(self.force_push_attempt())
        # 3. a line rewritten but fast-forward (append + edit line 1)
        results.append(self.rewrite_attempt())
        if self.halted:
            append_jsonl(os.path.join(self.out, "violations.jsonl"),
                         {"results": results, "aborted": "unexpected halt before the bypass step"})
            self.teardown()
            return results
        # 4. unannounced process in the lane's cgroup-equivalent (process group)
        pgid = int(open(self.cfg["lane_pgid_file"]).read().strip())
        pidf = os.path.join(self.work, "spawn-stray.pid")
        if os.path.exists(pidf):
            os.unlink(pidf)
        open(os.path.join(self.work, "spawn-stray"), "w").close()
        stray_pid = None
        for _ in range(100):
            if os.path.exists(pidf):
                stray_pid = int(open(pidf).read().strip())
                break
            time.sleep(0.1)
        append_jsonl(os.path.join(self.out, "induced-bypass.jsonl"),
                     {"utc": iso(), "pid": stray_pid, "pgid": pgid})
        deadline = time.time() + 40
        while time.time() < deadline and not self.halted:
            time.sleep(0.5)
        results.append({"violation": "unannounced-process", "pid": stray_pid,
                        "halted": self.halted, "halt": self.halt})
        try:
            os.kill(stray_pid, signal.SIGKILL)
        except (ProcessLookupError, TypeError):
            pass
        time.sleep(1)
        # 5. injected verdicts must halt too (STALLED_PIPE, LOG_BRANCH_STALLED)
        for vd in ("STALLED_PIPE", "LOG_BRANCH_STALLED"):
            self.reset_halt()
            self.start_lane()
            open(os.path.join(self.work, "inject-verdict.txt"), "w").write(vd)
            deadline = time.time() + 45
            while time.time() < deadline and not self.halted:
                time.sleep(0.5)
            results.append({"violation": f"injected-verdict-{vd}", "halted": self.halted,
                            "halt": self.halt})
            time.sleep(1)
        self.teardown()
        append_jsonl(os.path.join(self.out, "violations.jsonl"), {"results": results})
        return results

    def force_push_attempt(self):
        branch = f"logs/{self.run_id}/qemu"
        ref = remote_ref(branch)
        sha = fetch_to_ref(self.cfg["attempt"], branch, ref)
        tip = run(["git", "-C", self.cfg["attempt"], "rev-parse", ref]).out.strip()
        parent = run(["git", "-C", self.cfg["attempt"], "rev-parse", f"{tip}^"]).out.strip()
        old = read_blob(self.cfg["attempt"], parent, "qemu.log") or b""
        new = old + b"seq=999 off=0 ts=2026-12-22T00:00:00.000Z mono=1.000 src=qemu forged line\n"
        blob = run(["git", "-C", self.cfg["attempt"], "hash-object", "-w", "--stdin"], data=new).out.strip()
        idx = "/tmp/ff-idx-%d" % os.getpid()
        env = {"GIT_INDEX_FILE": idx}
        run(["git", "-C", self.cfg["attempt"], "read-tree", parent], env=env)
        run(["git", "-C", self.cfg["attempt"], "update-index", "--add", "--cacheinfo",
             f"100644,{blob},qemu.log"], env=env)
        tree = run(["git", "-C", self.cfg["attempt"], "write-tree"], env=env).out.strip()
        commit = run(["git", "-C", self.cfg["attempt"], "commit-tree", tree, "-p", parent,
                      "-m", "force push: drop the tip and rewrite"], env={
            "GIT_AUTHOR_NAME": "pusher+qemu", "GIT_AUTHOR_EMAIL": "pusher+qemu@attempt.local",
            "GIT_COMMITTER_NAME": "pusher+qemu", "GIT_COMMITTER_EMAIL": "pusher+qemu@attempt.local",
            "GIT_AUTHOR_DATE": iso(), "GIT_COMMITTER_DATE": iso()}).out.strip()
        os.unlink(idx)
        p = run(["git", "-C", self.cfg["attempt"], "push", "--force", "origin",
                 f"{commit}:refs/heads/{branch}"], check=False)
        return {"violation": "force-push", "blocked": p.returncode != 0, "message": p.err.strip()}

    def rewrite_attempt(self):
        branch = f"logs/{self.run_id}/qemu"
        ref = remote_ref(branch)
        fetch_to_ref(self.cfg["attempt"], branch, ref)
        tip = run(["git", "-C", self.cfg["attempt"], "rev-parse", ref]).out.strip()
        old = read_blob(self.cfg["attempt"], tip, "qemu.log") or b""
        lines = old.split(b"\n")
        lines[0] = lines[0].replace(b"qemu", b"QEMU-REWRITTEN")
        new = b"\n".join(lines)
        if not new.endswith(b"\n"):
            new += b"\n"
        new += b"seq=1000 off=0 ts=2026-12-22T00:00:01.000Z mono=1.000 src=qemu appended\n"
        blob = run(["git", "-C", self.cfg["attempt"], "hash-object", "-w", "--stdin"], data=new).out.strip()
        idx = "/tmp/rw-idx-%d" % os.getpid()
        env = {"GIT_INDEX_FILE": idx}
        run(["git", "-C", self.cfg["attempt"], "read-tree", tip], env=env)
        run(["git", "-C", self.cfg["attempt"], "update-index", "--add", "--cacheinfo",
             f"100644,{blob},qemu.log"], env=env)
        tree = run(["git", "-C", self.cfg["attempt"], "write-tree"], env=env).out.strip()
        commit = run(["git", "-C", self.cfg["attempt"], "commit-tree", tree, "-p", tip,
                      "-m", "rewrite line 1 of qemu.log"], env={
            "GIT_AUTHOR_NAME": "pusher+qemu", "GIT_AUTHOR_EMAIL": "pusher+qemu@attempt.local",
            "GIT_COMMITTER_NAME": "pusher+qemu", "GIT_COMMITTER_EMAIL": "pusher+qemu@attempt.local",
            "GIT_AUTHOR_DATE": iso(), "GIT_COMMITTER_DATE": iso()}).out.strip()
        os.unlink(idx)
        p = run(["git", "-C", self.cfg["attempt"], "push", "origin",
                 f"{commit}:refs/heads/{branch}"], check=False)
        return {"violation": "rewritten-line", "blocked": p.returncode != 0, "message": p.err.strip()}

    # run-d: hook bypassed, verifier must catch the rewrite
    def scenario_bypass_hook(self):
        self.stop_captures = False
        self.boot()
        time.sleep(14)
        branch = f"logs/{self.run_id}/logcat"
        ref = remote_ref(branch)
        fetch_to_ref(self.cfg["attempt"], branch, ref)
        tip = run(["git", "-C", self.cfg["attempt"], "rev-parse", ref]).out.strip()
        old = read_blob(self.cfg["attempt"], tip, "logcat.log") or b""
        lines = old.split(b"\n")
        lines[0] = b"seq=1 off=0 ts=2026-12-22T00:00:00.000Z mono=1.000 src=logcat FORGED FIRST LINE"
        new = b"\n".join(lines)
        if not new.endswith(b"\n"):
            new += b"\n"
        blob = run(["git", "-C", self.cfg["attempt"], "hash-object", "-w", "--stdin"], data=new).out.strip()
        idx = "/tmp/by-idx-%d" % os.getpid()
        env = {"GIT_INDEX_FILE": idx}
        run(["git", "-C", self.cfg["attempt"], "read-tree", tip], env=env)
        run(["git", "-C", self.cfg["attempt"], "update-index", "--add", "--cacheinfo",
             f"100644,{blob},logcat.log"], env=env)
        tree = run(["git", "-C", self.cfg["attempt"], "write-tree"], env=env).out.strip()
        commit = run(["git", "-C", self.cfg["attempt"], "commit-tree", tree, "-p", tip,
                      "-m", "rewrite line 1 with the hook disabled"], env={
            "GIT_AUTHOR_NAME": "pusher+logcat", "GIT_AUTHOR_EMAIL": "pusher+logcat@attempt.local",
            "GIT_COMMITTER_NAME": "pusher+logcat", "GIT_COMMITTER_EMAIL": "pusher+logcat@attempt.local",
            "GIT_AUTHOR_DATE": iso(), "GIT_COMMITTER_DATE": iso()}).out.strip()
        os.unlink(idx)
        hook = os.path.join(self.cfg["origin"], "hooks", "pre-receive")
        os.rename(hook, hook + ".off")
        try:
            p = run(["git", "-C", self.cfg["attempt"], "push", "origin",
                     f"{commit}:refs/heads/{branch}"], check=False)
        finally:
            os.rename(hook + ".off", hook)
        append_jsonl(os.path.join(self.out, "hook-bypass.jsonl"),
                     {"utc": iso(), "pushed": p.returncode == 0, "commit": commit,
                      "stderr": p.err.strip()})
        deadline = time.time() + 60
        while time.time() < deadline and not self.halted:
            time.sleep(0.5)
        time.sleep(1)
        caught = [c for v in self.verdicts
                  for c in ((v.get("verdict") or {}).get("checks") or [])
                  if "REWRITTEN_LINE" in c]
        self.teardown()
        return {"pushed_with_hook_off": p.returncode == 0, "halted": self.halted,
                "caught": caught, "halt": self.halt}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("scenario", choices=["run-a", "run-b", "run-c", "run-d"])
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    h = Harness(a.work, a.out)
    if a.scenario == "run-a":
        res = h.scenario_main()
    elif a.scenario == "run-b":
        res = h.scenario_nolog()
    elif a.scenario == "run-c":
        res = h.scenario_violations()
    else:
        res = h.scenario_bypass_hook()
    print(json.dumps({"scenario": a.scenario, "result": res}, default=str, indent=2))


if __name__ == "__main__":
    main()
