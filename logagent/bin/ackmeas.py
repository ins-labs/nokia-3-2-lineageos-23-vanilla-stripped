#!/usr/bin/env python3
"""Independent ack-latency measurer.

Polls the announce branch and, on each tip change, fetches and records the
wall-clock moment an ack line first becomes visible.  Latency is
`visible_utc - announce_utc`.  The log agent's self-reported ack_utc is
recorded too but never used for the latency (§15.3: no self-reported send
time is trusted).
"""
import argparse
import json
import os
import signal
import statistics
import sys
import time
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gitutil import fetch_to_ref, iso, ls_remote, read_blob, remote_ref
from layout import Layout

STOP = False


def on_term(signum, frame):
    global STOP
    STOP = True


def parse_utc(s):
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--interval", type=float, default=0.2)
    a = ap.parse_args()
    signal.signal(signal.SIGTERM, on_term)
    cfg = json.load(open(os.path.join(a.work, "config.json")))
    run = cfg["run"]
    L = Layout(cfg)
    branch = L.announce
    out = os.path.join(cfg["out"], "acks.jsonl")
    seen_tip = None
    seen_ack_tip = None
    announce = {}
    acked = {}
    while not STOP:
        refs = ls_remote(cfg["origin"], ["refs/heads/" + branch, "refs/heads/" + L.ack])
        tip = refs.get("refs/heads/" + branch)
        ack_tip = refs.get("refs/heads/" + L.ack)
        if tip and (tip != seen_tip or ack_tip != seen_ack_tip):
            sha = fetch_to_ref(cfg["logagent_repo"], branch, remote_ref(branch))
            ack_sha = fetch_to_ref(cfg["logagent_repo"], L.ack, remote_ref(L.ack)) if ack_tip else None
            if sha:
                visible = iso()
                a_lines = (read_blob(cfg["logagent_repo"], sha, "announce.jsonl") or b"").decode().splitlines()
                k_lines = (read_blob(cfg["logagent_repo"], ack_sha, "ack.jsonl") or b"").decode().splitlines() if ack_sha else []
                for ln in a_lines:
                    try:
                        rec = json.loads(ln)
                    except ValueError:
                        continue
                    announce.setdefault(rec["action_id"], rec)
                for ln in k_lines:
                    try:
                        rec = json.loads(ln)
                    except ValueError:
                        continue
                    aid = rec.get("action_id")
                    if aid in acked or aid not in announce:
                        continue
                    latency = (parse_utc(visible) - parse_utc(announce[aid]["announce_utc"])).total_seconds()
                    acked[aid] = {"action_id": aid, "announce_utc": announce[aid]["announce_utc"],
                                  "ack_visible_utc": visible, "ack_utc_self": rec.get("ack_utc"),
                                  "ack_latency_s": round(latency, 3), "ack_tip": sha}
                    with open(out, "a") as f:
                        f.write(json.dumps(acked[aid], sort_keys=True) + "\n")
                        f.flush()
                        os.fsync(f.fileno())
                seen_tip = sha
                seen_ack_tip = ack_tip
        time.sleep(a.interval)
    vals = [v["ack_latency_s"] for v in acked.values()]
    summary = {"n": len(vals), "min": min(vals) if vals else None,
               "median": round(statistics.median(vals), 3) if vals else None,
               "max": max(vals) if vals else None,
               "late_over_5s": sum(1 for v in vals if v > 5.0)}
    with open(os.path.join(cfg["out"], "ack-summary.json"), "w") as f:
        json.dump(summary, f, indent=2, sort_keys=True)
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
