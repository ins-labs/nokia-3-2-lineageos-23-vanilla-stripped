#!/usr/bin/env python3
"""announce-exec — the only path an announced action may take (§15.5, §15.7).

1. NO_LOG gate: every expected source's local heartbeat must be <=15 s old;
   otherwise refuse, record, execute nothing.
2. append the announce line, flush + fsync.
3. commit and push announce/<run> (fast-forward only); the push is the
   precondition for execution, the ack is not.
4. only after the push succeeds, run the exact command with ACTION_ID in env.
"""
import argparse
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gitutil import BranchWriter, iso, mono
from layout import Layout

HARD = 15.0


def heartbeat_age(path):
    if not os.path.exists(path):
        return None
    lines = open(path, "r", errors="replace").read().splitlines()
    if not lines:
        return None
    try:
        return time.monotonic() - float(lines[-1].split("mono=")[1].split()[0])
    except (IndexError, ValueError):
        return None


def append_jsonl(path, obj):
    with open(path, "a") as f:
        f.write(json.dumps(obj, sort_keys=True) + "\n")
        f.flush()
        os.fsync(f.fileno())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--action-id", required=True)
    ap.add_argument("--actor", default="ins")
    ap.add_argument("--reason", default="")
    ap.add_argument("--expect-source", default=None)
    ap.add_argument("--expect-pattern", default=None)
    ap.add_argument("--window", type=float, default=30.0)
    ap.add_argument("cmd", nargs=argparse.REMAINDER)
    a = ap.parse_args()
    cmd = a.cmd[1:] if a.cmd and a.cmd[0] == "--" else a.cmd
    if not cmd:
        sys.exit("announce_exec: no command given")

    cfg = json.load(open(os.path.join(a.work, "config.json")))
    run = cfg["run"]
    log_dir = cfg["log_dir"]
    attempt = cfg["attempt"]
    refusals = os.path.join(cfg["out"], "refusals.jsonl")

    # 1. NO_LOG gate over the whole expected-source set.
    dead = []
    for src in cfg["sources"]:
        age = heartbeat_age(os.path.join(log_dir, f"{src}.log"))
        if age is None or age > HARD:
            dead.append((src, age))
    if dead:
        for src, age in dead:
            shown = "missing" if age is None else f"{age:.1f}s"
            print(f"NO_LOG {src} age={shown}")
        append_jsonl(refusals, {"utc": iso(), "mono": mono(), "action_id": a.action_id,
                                "refused": "NO_LOG",
                                "sources": {s: (None if g is None else round(g, 2)) for s, g in dead},
                                "exact_command": " ".join(cmd), "executed": False,
                                "announce_appended": False})
        sys.exit(3)

    # 2. append the announce line.
    announce_local = os.path.join(attempt, "announce.jsonl")
    line = {"action_id": a.action_id, "actor": a.actor, "announce_utc": iso(),
            "announce_mono": mono(), "exact_command": " ".join(cmd),
            "expected_effect": {"source": a.expect_source, "pattern": a.expect_pattern,
                                "window_s": a.window},
            "reason": a.reason}
    with open(announce_local, "a") as f:
        f.write(json.dumps(line, sort_keys=True) + "\n")
        f.flush()
        os.fsync(f.fileno())

    # 3. push the announce branch before anything runs.
    data = open(announce_local, "rb").read()
    writer = BranchWriter(attempt, Layout(cfg).announce, "owner", "owner@attempt.local")
    r = writer.commit({"announce.jsonl": data}, f"announce {run} {a.action_id} mono={mono():.3f}")
    if not r["ok"]:
        print(f"INFRA_FAIL announce-push action_id={a.action_id} stderr={r['stderr']}")
        append_jsonl(os.path.join(cfg["out"], "infra-fail.jsonl"),
                     {"utc": iso(), "action_id": a.action_id, "kind": "announce-push-failed",
                      "stderr": r["stderr"], "executed": False})
        sys.exit(4)

    # 4. execute, only now.
    start_utc, start_mono = iso(), mono()
    env = dict(os.environ, ACTION_ID=a.action_id, RUN_ID=run)
    p = subprocess.run(cmd, env=env, capture_output=True, text=True)
    end_utc, end_mono = iso(), mono()
    with open(os.path.join(cfg["in_dir"], "actions.jsonl"), "a") as f:
        f.write(f"ACTION id={a.action_id} rc={p.returncode} start={start_utc} end={end_utc} "
                f"cmd={' '.join(cmd)}\n")
        f.flush()
        os.fsync(f.fileno())
    append_jsonl(os.path.join(cfg["out"], "actions-ledger.jsonl"),
                 {"action_id": a.action_id, "announce_utc": line["announce_utc"],
                  "announce_tip": r["sha"], "exec_start_utc": start_utc,
                  "exec_start_mono": start_mono, "exec_end_utc": end_utc,
                  "rc": p.returncode, "cmd": " ".join(cmd)})
    print(f"ACKED_AND_EXECUTED {a.action_id} tip={r['sha'][:12]} rc={p.returncode}")
    sys.exit(0)


if __name__ == "__main__":
    main()
