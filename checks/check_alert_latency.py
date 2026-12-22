#!/usr/bin/env python3
"""CHK-ALERT-LATENCY: every incident got a reaction, within 60 s on the host clock.

Plan row B14: "Instant reactions per source (ANR, panic, OOM, reset, pid churn, tombstone) same
pass | check: `alert-latency`", with the bound Moos ruled on 2026-12-22: instant = 60 s host.

Two records the lane writes, joined on `event_id`:

  alert-events.jsonl      one line per incident, from the host-side reader
                          (scripts/loki-logcat.py, emit_event): event_id, source, host_mono,
                          host_utc, process, pid, run, guest_logcat_time
  alert-reactions.jsonl   one line per response, from scripts/alert-react.py: event_id, host_mono,
                          host_utc, actor, note, run

The subtraction is host_mono minus host_mono. The guest logcat stamp is carried in the event for
context and is never subtracted, because the guest clock runs at a different rate (B9).

Sources decided, all six: anr, panic, oom, reset, pid-churn, tombstone.

What is refused, and why:

  ALERT-NOT-RECORDED   no alert-events.jsonl: the lane emitted nothing, so nothing is decided
                       (exit 2)
  ALERT-EVENT-MALFORMED an event line is missing a field, or host_mono is not a number
  ALERT-SOURCE-UNKNOWN an event names a source outside the six: the row names six, and a seventh
                       would be decided by nobody
  ALERT-SOURCES-MISSING one of the six sources has no event in this pass. An absent source is a
                       FAIL and never a skip: a pass that could not see OOM has not shown it would
                       have reacted to one
  ALERT-UNANSWERED     an event has no reaction at all: the FAIL is named by event id and source
  ALERT-LATE           the reaction's host_mono is more than the bound after the event's, with both
                       numbers named
  ALERT-REACTION-MALFORMED a reaction line is missing its event_id or host_mono

usage: check_alert_latency.py <lane-dir> [--bound-s 60]
exit 0 when every event was answered inside the bound and all six sources appeared, 1 otherwise,
2 when there is nothing to decide.
"""
import argparse
import json
import sys
from pathlib import Path

SOURCES = ("anr", "panic", "oom", "reset", "pid-churn", "tombstone")


def load(path, label, code):
    rows = []
    for number, line in enumerate(path.read_text(errors="replace").splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        try:
            record = json.loads(line)
        except ValueError:
            print(f"FATAL CHK-ALERT-LATENCY {code}: {label}:{number} is not JSON: {line[:120]}")
            return None
        rows.append((number, record))
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("lane")
    ap.add_argument("--bound-s", type=float, default=60.0)
    args = ap.parse_args()
    lane = Path(args.lane)
    events_path = lane / "alert-events.jsonl"
    reactions_path = lane / "alert-reactions.jsonl"

    if not events_path.exists():
        print(f"FATAL CHK-ALERT-LATENCY ALERT-NOT-RECORDED: {events_path} is absent: the lane emitted no "
              "alert event, so no reaction can be judged")
        return 2
    events = load(events_path, "alert-events.jsonl", "ALERT-EVENT-MALFORMED")
    if events is None:
        return 1
    if not events:
        print(f"FATAL CHK-ALERT-LATENCY ALERT-NOT-RECORDED: {events_path} holds no event")
        return 2

    seen = set()
    for number, event in events:
        for field in ("event_id", "source", "host_mono", "host_utc"):
            if field not in event:
                print(f"FATAL CHK-ALERT-LATENCY ALERT-EVENT-MALFORMED: alert-events.jsonl:{number} has no "
                      f"{field}: {json.dumps(event)[:140]}")
                return 1
        try:
            float(event["host_mono"])
        except (TypeError, ValueError):
            print(f"FATAL CHK-ALERT-LATENCY ALERT-EVENT-MALFORMED: alert-events.jsonl:{number} host_mono is "
                  f"not a number: {event['host_mono']!r}")
            return 1
        if event["source"] not in SOURCES:
            print(f"FATAL CHK-ALERT-LATENCY ALERT-SOURCE-UNKNOWN: alert-events.jsonl:{number} names source "
                  f"{event['source']!r}, and the row names exactly {', '.join(SOURCES)}")
            return 1
        seen.add(event["source"])

    reactions = {}
    if reactions_path.exists():
        rows = load(reactions_path, "alert-reactions.jsonl", "ALERT-REACTION-MALFORMED")
        if rows is None:
            return 1
        for number, reaction in rows:
            if "event_id" not in reaction or "host_mono" not in reaction:
                print(f"FATAL CHK-ALERT-LATENCY ALERT-REACTION-MALFORMED: alert-reactions.jsonl:{number} has "
                      f"no event_id or host_mono: {json.dumps(reaction)[:140]}")
                return 1
            try:
                reactions.setdefault(reaction["event_id"], []).append(float(reaction["host_mono"]))
            except (TypeError, ValueError):
                print(f"FATAL CHK-ALERT-LATENCY ALERT-REACTION-MALFORMED: alert-reactions.jsonl:{number} "
                      f"host_mono is not a number: {reaction['host_mono']!r}")
                return 1

    missing_sources = [s for s in SOURCES if s not in seen]
    if missing_sources:
        print(f"FATAL CHK-ALERT-LATENCY ALERT-SOURCES-MISSING: no event for {', '.join(missing_sources)} in "
              f"this pass; a source that never fired is not a source that was reacted to")
        return 1

    unanswered, late = [], []
    for number, event in events:
        stamps = reactions.get(event["event_id"])
        if not stamps:
            unanswered.append(f"{event['event_id']} ({event['source']}, process {event.get('process')})")
            continue
        first = min(stamps)
        latency = first - float(event["host_mono"])
        if latency > args.bound_s:
            late.append(f"{event['event_id']} ({event['source']}): reacted {latency:.1f}s after the event, "
                        f"bound {args.bound_s:g}s (event host_mono {float(event['host_mono']):.3f}, reaction "
                        f"host_mono {first:.3f})")
    if unanswered:
        print(f"FATAL CHK-ALERT-LATENCY ALERT-UNANSWERED: {len(unanswered)} event(s) with no reaction: "
              f"{'; '.join(unanswered[:5])}")
        return 1
    if late:
        print(f"FATAL CHK-ALERT-LATENCY ALERT-LATE: {len(late)} reaction(s) outside the bound: "
              f"{'; '.join(late[:5])}")
        return 1

    worst = max((min(reactions[e["event_id"]]) - float(e["host_mono"])) for _n, e in events)
    print(f"alert latency: {len(events)} event(s) across all six sources, every one answered, "
          f"slowest {worst:.1f}s against a {args.bound_s:g}s bound")
    return 0


if __name__ == "__main__":
    sys.exit(main())
