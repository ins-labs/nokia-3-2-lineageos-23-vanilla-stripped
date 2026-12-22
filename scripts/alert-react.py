#!/usr/bin/env python3
"""Write the log agent's reaction to one alert event, for B14's latency check.

B14: "Instant reactions per source (ANR, panic, OOM, reset, pid churn, tombstone) same pass", with
the bound Moos ruled on 2026-12-22: instant = 60 s on the host clock.

The lane's host-side reader writes one event per incident to alert-events.jsonl, stamped with
host_mono at the moment it saw the line (scripts/loki-logcat.py, emit_event). This is the other
half: the agent calls it when it responds, and it records the event it answers and its own
host_mono. The check joins the two on event_id and subtracts two host stamps - never a guest
stamp, which runs at a different rate (B9).

usage:
  scripts/alert-react.py <outdir> <event-id> [--actor <name>] [--note <text>]

Writes one line to <outdir>/alert-reactions.jsonl:
  {"event_id": ..., "host_mono": ..., "host_utc": ..., "actor": ..., "note": ..., "run": ...}

An event id that does not exist in alert-events.jsonl is refused (exit 2): a reaction to nothing is
not a reaction, and the check would otherwise never see the mistake.
"""
import argparse
import json
import pathlib
import sys
import time


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("outdir")
    ap.add_argument("event_id")
    ap.add_argument("--actor", default="logagent")
    ap.add_argument("--note", default="")
    args = ap.parse_args()

    out = pathlib.Path(args.outdir)
    events = out / "alert-events.jsonl"
    if not events.exists():
        print(f"alert-react: no {events}; nothing to react to", file=sys.stderr)
        return 2
    known = set()
    for line in events.read_text(errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            known.add(json.loads(line).get("event_id"))
        except ValueError:
            continue
    if args.event_id not in known:
        print(f"alert-react: {args.event_id} is not in {events.name}; refusing to record a reaction "
              f"to an event that is not there", file=sys.stderr)
        return 2
    record = dict(event_id=args.event_id, host_mono=time.monotonic(),
                  host_utc=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                  actor=args.actor, note=args.note,
                  run=next((json.loads(l).get("run") for l in events.read_text(errors="replace").splitlines()
                            if l.strip() and json.loads(l).get("event_id") == args.event_id), None))
    with (out / "alert-reactions.jsonl").open("a") as stream:
        stream.write(json.dumps(record) + "\n")
    print(f"alert-react: {args.event_id} answered by {args.actor}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
