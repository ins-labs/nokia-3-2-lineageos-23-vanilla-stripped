#!/usr/bin/env python3
"""Bring the eight forwarders up for a real lane, from the lane's own captures.

The lane's captures are files the pass already writes (`serial.log`,
`guest-logcat.txt`, QEMU's `-D` trace, the step's tee, STATE/EVENTS, the Loki
push result).  This maps each of §15.1's eight sources onto the file that
carries it, starts one `producer.py` per source — the only writer of that
source's log and of its branch — and records their pids so the supervisor can
stop them.

A capture file that does not exist yet is created empty: a source with nothing
in it must be a named FAIL (`SOURCE-EMPTY`, `HEARTBEAT-GAP`), never a source
that was quietly not started.

    lanestart.py --work <work> --run <run> --captures <dir> [--capture src=path ...]
                 [--preflight] [--cycle-min 60 --cycle-max 600]
                 [--owner-party ins --log-agent-party moos]

`--owner-party`/`--log-agent-party` are forwarded to preflight, which is what installs each
clone's refgate and writes the ref map the hook enforces; a same-party attempt has to say so here
or its own verifier is refused as a stranger.

`--preflight` creates the attempt refs and the eight log branches first (a
local bare origin, protection hook included).  Without it the work dir must
already have `config.json`, i.e. the refs exist.
"""
import argparse
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))

# §15.1 source -> the lane file that carries it.  Anything the lane names with
# --capture overrides the default; a default that is missing is created empty.
DEFAULT_CAPTURE = {
    "serial-hvc1": "serial.log",
    "logcat": "guest-logcat.txt",
    "dmesg": "dmesg.feed",
    "tombstone-anr": "tombstone.feed",
    "qemu": "qemu.raw.log",
    "actions": "actions.feed",
    "heartbeat": "heartbeat.feed",
    "loki": "loki.feed",
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--run", required=True)
    ap.add_argument("--captures", required=True, help="the lane's capture directory")
    ap.add_argument("--capture", action="append", default=[],
                    help="src=path, repeatable; overrides the default file for that source")
    ap.add_argument("--out", default=None, help="where the run's own records go (default <work>/out)")
    ap.add_argument("--preflight", action="store_true", help="create the refs and branches first")
    ap.add_argument("--cycle-min", type=float, default=60.0)
    ap.add_argument("--cycle-max", type=float, default=600.0)
    ap.add_argument("--first-cycle-s", type=float, default=1.0)
    ap.add_argument("--reply-timeout", type=float, default=60.0)
    ap.add_argument("--owner-party", default="ins")
    ap.add_argument("--log-agent-party", default="moos")
    a = ap.parse_args()

    out = a.out or os.path.join(a.work, "out")
    os.makedirs(out, exist_ok=True)
    if a.preflight:
        cmd = [sys.executable, os.path.join(HERE, "preflight.py"), "--work", a.work,
               "--run", a.run, "--out", out, "--fresh",
               "--cycle-min", str(a.cycle_min), "--cycle-max", str(a.cycle_max),
               "--first-cycle-s", str(a.first_cycle_s), "--reply-timeout", str(a.reply_timeout),
               "--owner-party", a.owner_party, "--log-agent-party", a.log_agent_party]
        p = subprocess.run(cmd, capture_output=True, text=True)
        if p.returncode != 0:
            print(f"FAIL lanestart preflight rc={p.returncode}\n{p.stdout}{p.stderr}", flush=True)
            return 3
    cfg_path = os.path.join(a.work, "config.json")
    try:
        cfg = json.load(open(cfg_path))
    except (OSError, ValueError) as exc:
        print(f"FAIL lanestart: no usable {cfg_path}: {exc}; run with --preflight", flush=True)
        return 3

    mapping = dict(DEFAULT_CAPTURE)
    for item in a.capture:
        src, _, path = item.partition("=")
        if not path:
            print(f"FAIL lanestart: --capture {item!r} is not src=path", flush=True)
            return 3
        mapping[src] = path
    os.makedirs(a.captures, exist_ok=True)

    pids = {}
    for src in cfg["sources"]:
        rel = mapping.get(src)
        if rel is None:
            print(f"FAIL lanestart: no capture file for source {src}", flush=True)
            return 3
        path = rel if os.path.isabs(rel) else os.path.join(a.captures, rel)
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        open(path, "a").close()
        extra = ["--work", a.work, "--run", a.run, "--source", src,
                 "--heartbeat-s", str(cfg.get("heartbeat_s", 10.0)),
                 "--push-every-s", str(cfg.get("push_every_s", 10.0)),
                 "--tail", path]
        log = open(os.path.join(out, f"forwarder-{src}.log"), "ab")
        p = subprocess.Popen([sys.executable, os.path.join(HERE, "producer.py")] + extra,
                             stdout=log, stderr=subprocess.STDOUT, cwd=a.work)
        pids[src] = p.pid
        print(f"forwarder {src} pid={p.pid} capture={path}", flush=True)

    with open(os.path.join(a.work, "forwarders.pids"), "w") as f:
        for src, pid in sorted(pids.items()):
            f.write(f"{src} {pid}\n")
    with open(os.path.join(a.work, "captures.json"), "w") as f:
        json.dump({"captures": {s: (mapping[s] if os.path.isabs(mapping[s])
                                   else os.path.join(a.captures, mapping[s]))
                                for s in cfg["sources"]}}, f, indent=2, sort_keys=True)
    time.sleep(0.5)
    dead = [s for s, pid in pids.items() if not os.path.exists(f"/proc/{pid}")]
    if dead:
        print(f"FAIL lanestart: forwarder(s) exited at once: {', '.join(sorted(dead))}", flush=True)
        return 4
    print(json.dumps({"forwarders": len(pids), "run": a.run, "captures": a.captures}), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
