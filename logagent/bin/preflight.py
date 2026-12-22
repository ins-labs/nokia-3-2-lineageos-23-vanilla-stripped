#!/usr/bin/env python3
"""Preflight (§15.6 LOG-01..LOG-06 creation gates).

Creates the local origin, installs the protection hook, creates the eight
orphan log branches with their preflight heartbeat, the announce branch with
its two empty files and the verdict branch with its two empty files, records
branch creation + protection state + role assignment + clock offset in the
ledger, and writes the config both sides read.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gitutil import BranchWriter, iso, ls_remote, mono, run

SOURCES = ["serial-hvc1", "logcat", "dmesg", "tombstone-anr",
           "qemu", "actions", "heartbeat", "loki"]


def write_json(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(obj, f, indent=2, sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--run", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--cycle-s", type=float, default=12.0)
    ap.add_argument("--poll-s", type=float, default=2.0)
    ap.add_argument("--heartbeat-s", type=float, default=10.0)
    ap.add_argument("--push-every-s", type=float, default=10.0)
    ap.add_argument("--fresh", action="store_true", help="wipe the work dir")
    ap.add_argument("--owner-party", default="ins")
    ap.add_argument("--log-agent-party", default="moos")
    ap.add_argument("--cycle-min", type=float, default=60.0, help="B5 lower bound (60 s)")
    ap.add_argument("--cycle-max", type=float, default=600.0, help="B5 upper bound (600 s)")
    ap.add_argument("--first-cycle-s", type=float, default=1.0, help="§15.3: first cycle 1 s")
    ap.add_argument("--reply-timeout", type=float, default=60.0, help="§15.3: no reply 60 s = FAIL")
    ap.add_argument("--epoch", default=None, help="context epoch the replies must echo")
    a = ap.parse_args()

    if a.fresh and os.path.isdir(a.work):
        shutil.rmtree(a.work)
    os.makedirs(a.work, exist_ok=True)
    os.makedirs(a.out, exist_ok=True)

    origin = os.path.join(a.work, "origin.git")
    if not os.path.isdir(origin):
        run(["git", "init", "-q", "--bare", "-b", "main", origin])
    hook_src = os.path.join(os.path.dirname(os.path.abspath(__file__)), "hooks", "pre-receive")
    hook_dst = os.path.join(origin, "hooks", "pre-receive")
    shutil.copyfile(hook_src, hook_dst)
    os.chmod(hook_dst, 0o755)
    with open(os.path.join(origin, "parties.json"), "w") as f:
        json.dump({"run": a.run, "owner": a.owner_party, "log_agent": a.log_agent_party},
                  f, indent=2, sort_keys=True)
        f.flush()
        os.fsync(f.fileno())

    repos = {}
    refgate = os.path.join(os.path.dirname(os.path.abspath(__file__)), "refgate.py")
    for name in ("attempt", "logagent", "poll"):
        d = os.path.join(a.work, name)
        if not os.path.isdir(d):
            run(["git", "clone", "-q", origin, d])
        run(["git", "-C", d, "config", "user.name", "preflight"])
        run(["git", "-C", d, "config", "user.email", "preflight@system.local"])
        party = a.log_agent_party if name == "logagent" else a.owner_party
        run(["git", "-C", d, "config", "remote.origin.receivepack",
             f"python3 {refgate} {party}"])
        repos[name] = d

    ledger = os.path.join(a.out, "ledger.jsonl")
    if a.fresh and os.path.exists(ledger):
        os.unlink(ledger)

    def record(kind, **kw):
        entry = {"utc": iso(), "mono": mono(), "kind": kind}
        entry.update(kw)
        with open(ledger, "a") as f:
            f.write(json.dumps(entry, sort_keys=True) + "\n")
            f.flush()
            os.fsync(f.fileno())

    log_dir = os.path.join(a.work, "logs", a.run)
    reply_dir = os.path.join(a.work, "replies", a.run)
    os.makedirs(log_dir, exist_ok=True)
    os.makedirs(reply_dir, exist_ok=True)
    os.makedirs(os.path.join(a.work, "in"), exist_ok=True)
    os.makedirs(os.path.join(a.work, "executed"), exist_ok=True)

    # §15.1 source 5: QEMU's own -D trace is written beside the forwarder's file, never into
    # it.  Moos ruled 2026-12-22 that the forwarder owns logs/<run>/qemu.log, so a config that
    # points QEMU's raw output at the forwarder's output is refused here, before a lane starts.
    qemu_raw = os.path.join(a.work, "in", "qemu.raw.log")
    if os.path.realpath(qemu_raw) == os.path.realpath(os.path.join(log_dir, "qemu.log")):
        sys.exit("preflight FAIL: QEMU raw output and the forwarder's qemu.log are the same "
                 "file; one file, one writer (§15.1 source 5)")

    refs_before = ls_remote(origin)
    for src in SOURCES:
        branch = f"logs/{a.run}/{src}"
        if f"refs/heads/{branch}" in refs_before:
            continue
        path = os.path.join(log_dir, f"{src}.log")
        line = (f"seq=1 off=0 ts={iso()} mono={mono():.3f} src={src} "
                f"HEARTBEAT preflight capture_pid=0 payload_seq=0\n")
        with open(path, "w") as f:
            f.write(line)
            f.flush()
            os.fsync(f.fileno())
        w = BranchWriter(repos["attempt"], branch, f"pusher+{src}", f"pusher+{src}@attempt.local")
        r = w.commit({f"{src}.log": line.encode()},
                     f"log {a.run} {src} seq=1 bytes={len(line.encode())} mono={mono():.3f} preflight")
        if not r["ok"]:
            sys.exit(f"preflight: could not create {branch}: {r['stderr']}")
        record("branch-created", branch=branch, tip=r["sha"], mono=mono(), source=src)

    branches = [(f"{a.owner_party}/announce/{a.run}", {"announce.jsonl": b""}),
                (f"{a.log_agent_party}/ack/{a.run}", {"ack.jsonl": b""}),
                (f"{a.log_agent_party}/verdict/{a.run}", {"alerts.jsonl": b"", "verdict.json": b""}),
                (f"{a.owner_party}/halt/{a.run}", {"halt.jsonl": b""}),
                (f"{a.owner_party}/halt-ready/{a.run}", {"halt-ready.json": b""})]
    for branch, files in branches:
        if f"refs/heads/{branch}" in refs_before:
            continue
        # each party creates its own refs: the endpoint, not the author, decides
        owner_repo = repos["logagent"] if branch.startswith(a.log_agent_party + "/") else repos["attempt"]
        w = BranchWriter(owner_repo, branch, "preflight", "preflight@system.local")
        r = w.commit(files, f"preflight: create {branch} (two files, one writer each)")
        if not r["ok"]:
            sys.exit(f"preflight: could not create {branch}: {r['stderr']}")
        record("branch-created", branch=branch, tip=r["sha"], mono=mono())

    refs = ls_remote(origin)
    log_refs = sorted(r for r in refs if r.startswith(f"refs/heads/logs/{a.run}/"))
    protection = {"logs/*": "protected(hook: fast-forward + append-only + one writer)",
                  "announce/*": "protected(hook: fast-forward + append-only + one writer per file)",
                  "verdict/*": "protected(hook: fast-forward + one writer)"}
    record("single-writer", file="logs/%s/qemu.log" % a.run, writer="forwarder",
           raw_source=qemu_raw,
           note="§15.1 source 5 raw QEMU output lives in in/qemu.raw.log and is tailed by the "
                "forwarder; the forwarder is the only writer of logs/<run>/qemu.log")
    record("preflight", protection=protection, log_branch_count=len(log_refs),
           attempt_refs=sorted(r.split("refs/heads/")[-1] for r in refs
                              if r.split("refs/heads/")[-1].split("/")[0] in
                              (a.owner_party, a.log_agent_party)),
           roles={"attempt_owner": "ins", "log_agent": "moos",
                  "cross_party": True,
                  "note": "§15.7 cross-party rule; §15.10 same-party experiment not exercised here"},
           clock_offset_ms=0.0, clock_note="both sides on one host; NTP offset check is trivial locally")

    cfg = {
        "owner_party": a.owner_party, "log_agent_party": a.log_agent_party,
        "origin": origin, "attempt": repos["attempt"], "logagent_repo": repos["logagent"],
        "poll_repo": repos["poll"],
        "run": a.run, "sources": SOURCES, "log_dir": log_dir, "replies_dir": reply_dir,
        "epoch": a.epoch or f"{a.run}-e1", "qemu_raw": qemu_raw,
        "in_dir": os.path.join(a.work, "in"), "work": a.work, "out": a.out,
        "cycle_s": a.cycle_s, "poll_s": a.poll_s,
        "cycle_min": a.cycle_min, "cycle_max": a.cycle_max,
        "first_cycle_s": a.first_cycle_s, "reply_timeout": a.reply_timeout,
        "heartbeat_s": a.heartbeat_s, "push_every_s": a.push_every_s,
        "lane_pgid_file": os.path.join(a.work, "lane.pgid"),
        "exempt_cmdlines": ["qemu-system", "logfwd", "producer.py", "lane.py",
                            "logagent.py", "ackmeas.py", "announce_exec.py"],
        "operator_uids": [os.getuid()],
    }
    write_json(os.path.join(a.work, "config.json"), cfg)
    print(json.dumps({"origin": origin, "run": a.run, "log_branches": len(log_refs),
                      "config": os.path.join(a.work, "config.json")}))


if __name__ == "__main__":
    main()
