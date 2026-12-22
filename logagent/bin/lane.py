#!/usr/bin/env python3
"""Stand-in for the QEMU lane: a long-running process in its own session that
the owner harness kills when the verdict says halt.  It appends its state to
the heartbeat source's input file (§15.1 source 7)."""
import argparse
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gitutil import iso

ap = argparse.ArgumentParser()
ap.add_argument("--work", required=True)
a = ap.parse_args()
cfg = json.load(open(os.path.join(a.work, "config.json")))
os.makedirs(cfg["in_dir"], exist_ok=True)
hb = os.path.join(cfg["in_dir"], "heartbeat.jsonl")
log = open(os.path.join(cfg["out"], "lane.log"), "a", buffering=1)
open(cfg["lane_pgid_file"], "w").write(str(os.getpid()))
phase = "boot"
i = 0
stray_req = os.path.join(a.work, "spawn-stray")
stray_pid = os.path.join(a.work, "spawn-stray.pid")
while True:
    i += 1
    if os.path.exists(stray_req):
        # test-only: an operator process inside the lane's process group with no
        # ACTION_ID, so the bypass scan has something real to find
        child = subprocess.Popen(["/bin/sh", "-c", "sleep 60"])
        open(stray_pid, "w").write(str(child.pid))
        os.unlink(stray_req)
    with open(hb, "a") as f:
        f.write(f"LANE phase={phase} tick={i} pid={os.getpid()}\n")
    log.write(f"{iso()} LANE phase={phase} tick={i}\n")
    time.sleep(1)
