#!/usr/bin/env python3
"""CHK-LOGTEST: all eight log sources were live, line by line, for the whole attempt.

Rules: B1 (primary), B2, B3, B4, B5, B6 and B7 of the plan's `RULES.md`
(`moos-labs/gsi-boot-review`), which is section 15 of `09-detailed-extraction.md`.

Usage:

    checks/check_logtest.py --run-dir logs/<run-id>          # a lane's own log directory
    checks/check_logtest.py --run-dir <lane dir>             # or the dir holding logs/ and replies/
    checks/check_logtest.py --run-dir logs/<run-id> --logs-only
    checks/check_logtest.py --selftest                       # every FATAL, on purpose

Exit 0 when every one of the eight sources was live line by line for the whole attempt and every
countdown cycle left a verdict that holds. Exit 1 with one `FATAL CHK-LOGTEST <CODE> ...` line per
violation, each naming the source and the evidence. Exit 2 when the check itself cannot run.

What "live line by line" means here, and where each part comes from:

  B2  all eight sources of section 15.1 have a log file. A missing file is a FAIL, never a quiet
      source.
  B3  every line carries `seq=<n> off=<byte> ts=<ISO8601 UTC> mono=<host seconds> src=<source>`
      (the section 15.2 forwarder). seq starts at 1 and advances by one per line with no gap; `off`
      is the byte offset of that record in the file; `src` is the file's own source.
  B4  the forwarder writes a HEARTBEAT line at least every 10 s (section 15.2), so two consecutive
      lines of one source may not be more than 15 s apart, and no source's last line may be more
      than 15 s before the attempt's last line. That is B4's in-cycle bound, `alive()`.
      B4's third clause is the cycle-entry gate (section 15.3.1): at the start of every cycle,
      before the challenge is issued, every source's heartbeat age must be <=60 s. A source
      already past 60 s at a cycle's `zero_mono` is a FAIL naming that source and the age
      (CYCLE-START-AGE). The plan states that this gate is the cycle-entry bound only and that
      the stricter 15 s bound stands; on these artefacts the 60 s gate therefore cannot fire
      without the 15 s bound also firing, because a source 61 s dead at a cycle start is also
      more than 15 s stale against the attempt's end. It is enforced because B4 names it, and it
      is not claimed to detect anything the 15 s bound misses.
      The forwarder's own 10 s cadence is a runtime property of the forwarder; what is decidable
      here is its consequence, the 15 s bound. No artefact records the emitted cadence.
  B5  every countdown cycle left a `challenge-<n>.json`, and every cycle after the first starts at
      least 60 s after the previous one (section 15.3: first cycle 1 s, later 60-600 s).
  B6  the reply for a cycle is the log's last five lines inside the offset the reply reports, byte
      for byte, and the seq at that offset is the seq it reports.
  B7  the cycle's nonce is in the reported prefix (in-band sources) or the reported seq is at or
      past the sidecar snapshot (guest sources).

The attempt's own end is the last `mono` of any source, so sources are compared to each other and
never to the wall clock of whoever runs the check. A verdict from this check therefore does not
depend on when it runs, and re-running it on an archived lane gives the same answer.

What it cannot decide from artefacts is listed in `checks/fragments/logtest.yml`: the canary-to-
report latency, the 60 s no-reply timeout, the tiered p95 bounds and the watchdog all need the
verifier's own host-monotonic clock while the lane runs.
"""
import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ID = "CHK-LOGTEST"

# section 15.1, in the plan's own order. The set is exactly these eight (B2).
SOURCES = ("serial-hvc1", "logcat", "dmesg", "tombstone-anr",
           "qemu", "actions", "heartbeat", "loki")

# section 15.3: guest sources take the canary as a sidecar, host sources in-band.
GUEST = ("logcat", "dmesg")

HEARTBEAT_MAX_S = 15.0      # B4, the in-cycle bound (`alive()`)
CYCLE_START_MAX_S = 60.0    # B4, the cycle-entry gate (section 15.3.1), checked at zero_mono
CYCLE_MIN_S = 60.0          # B5, every cycle after the first
CYCLE_MAX_S = 600.0         # B5, and the ceiling on the same interval
REPLY_LINES = 5             # section 15.3, "last 5 lines of EVERY log"
MAX_PER_CODE_SOURCE = 2     # keep a broken log from flooding the report

LINE = re.compile(r"^seq=(\d+) off=(\d+) ts=(\S+) mono=(-?\d+(?:\.\d+)?) src=(\S+)(?: (.*))?$")
ISO = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z$")
CHALLENGE = re.compile(r"^challenge-(\d+)\.json$")


class CantRun(Exception):
    """The check cannot decide: wrong arguments, missing directory, unreadable input."""


class Findings:
    def __init__(self):
        self.items = []          # (code, source, detail)
        self.counts = {}

    def add(self, code, src, detail):
        key = (code, src)
        n = self.counts.get(key, 0) + 1
        self.counts[key] = n
        if n <= MAX_PER_CODE_SOURCE:
            self.items.append((code, src, detail))
        elif n == MAX_PER_CODE_SOURCE + 1:
            self.items.append((code, src, "further instances for this source suppressed"))

    def codes(self):
        return sorted({code for code, _ in self.counts})

    def codes_for(self, src):
        return sorted({code for (code, s) in self.counts if s == src})

    def __bool__(self):
        return bool(self.counts)


def seq_of(raw):
    """The seq field of one raw log line, or None."""
    m = LINE.match(raw.decode("utf-8", "replace"))
    return int(m.group(1)) if m else None


def read_source(logs_dir, src, findings):
    """Parse one source's log. None when the file is missing or unusable."""
    path = logs_dir / f"{src}.log"
    if not path.is_file():
        findings.add("SOURCE-MISSING", src,
                     f"no {src}.log in {logs_dir}; B2: a missing file is a FAIL, never a quiet source")
        return None
    try:
        data = path.read_bytes()
    except OSError as exc:
        findings.add("SOURCE-UNREADABLE", src, f"{src}.log: {exc}")
        return None
    if not data:
        findings.add("SOURCE-EMPTY", src, f"{src}.log is 0 bytes; the source never wrote a line")
        return None
    if not data.endswith(b"\n"):
        findings.add("PARTIAL-LINE", src,
                     f"{src}.log does not end with a newline: the last record was torn mid-write")

    chunks = data.split(b"\n")
    if chunks and chunks[-1] == b"":
        chunks.pop()

    recs = []
    pos = 0
    want_seq = 1
    prev_mono = None
    for n, raw in enumerate(chunks, 1):
        start = pos
        pos += len(raw) + 1
        text = raw.decode("utf-8", "replace")
        m = LINE.match(text)
        if not m:
            findings.add("LINE-UNPARSED", src,
                         f"{src}.log:{n} carries no seq/off/ts/mono/src prefix: {text[:100]!r}")
            continue
        seq, off, ts, mono, line_src = (int(m.group(1)), int(m.group(2)), m.group(3),
                                        float(m.group(4)), m.group(5))
        if line_src != src:
            findings.add("SRC-MISMATCH", src, f"{src}.log:{n} says src={line_src}")
        if off != start:
            findings.add("OFF-MISMATCH", src,
                         f"{src}.log:{n} off={off} but the record starts at byte {start}; the "
                         f"offset prefix no longer describes this file")
        if seq != want_seq:
            if seq > want_seq:
                why = f"seq={seq} where {want_seq} was next: {seq - want_seq} line(s) missing (B3)"
            else:
                why = f"seq={seq} where {want_seq} was next: the counter went backwards"
            findings.add("SEQ-GAP", src, f"{src}.log:{n} {why}")
        want_seq = seq + 1
        if not ISO.match(ts):
            findings.add("TS-UNPARSED", src, f"{src}.log:{n} ts={ts} is not ISO8601 UTC")
        if prev_mono is not None:
            if mono < prev_mono:
                findings.add("MONO-BACKWARDS", src,
                             f"{src}.log:{n} mono={mono:.3f} is before the previous line's "
                             f"{prev_mono:.3f}; host monotonic is the only latency clock (B9)")
            elif mono - prev_mono > HEARTBEAT_MAX_S:
                findings.add("HEARTBEAT-GAP", src,
                             f"{src}.log:{n} {mono - prev_mono:.1f}s with no line "
                             f"(seq {seq - 1} at mono={prev_mono:.3f} to seq {seq}); B4 allows 15 s")
        prev_mono = mono
        recs.append({"lineno": n, "seq": seq, "off": off, "mono": mono, "text": text})
    if not recs:
        findings.add("SOURCE-EMPTY", src,
                     f"{src}.log holds {len(data)} bytes and not one parseable record")
        return None
    return {"path": path, "data": data, "recs": recs}


def end_age(per_source, findings):
    """Compare every source's last line to the attempt's last line. Returns (start, end)."""
    ends = {s: r["recs"][-1]["mono"] for s, r in per_source.items() if r}
    if not ends:
        return None, None
    attempt_end = max(ends.values())
    attempt_start = min(r["recs"][0]["mono"] for r in per_source.values() if r)
    for src in SOURCES:
        if src not in ends:
            continue
        age = attempt_end - ends[src]
        if age > HEARTBEAT_MAX_S:
            findings.add("HEARTBEAT-STALE", src,
                         f"last line at mono={ends[src]:.3f} is {age:.1f}s before the attempt's "
                         f"last line at mono={attempt_end:.3f}; B4 allows 15 s")
    return attempt_start, attempt_end


def bounded_prefix(data, off, want_seq):
    """The log as the reply says it saw it.

    Returns (prefix bytes, prefix lines as bytes), or (None, None) when `off` is outside the file.

    The plan's reply spec calls `off` the byte offset "of its last reported line" (the record's
    start), while its sample verifier slices `data[:off]` and compares `prefix[-1]`'s seq to the
    reported seq, which only holds if `off` is the end of that line. Both readings are accepted:
    the end-offset reading first, because that is the code the plan ships, then the start-offset
    reading, so a lane that followed the prose is not failed for the plan's own ambiguity.
    """
    if off < 0 or off > len(data):
        return None, None
    prefix = data[:off]
    lines = prefix.split(b"\n")
    if lines and lines[-1] == b"":
        lines.pop()
    if lines and seq_of(lines[-1]) == want_seq:
        return prefix, lines
    nxt = data[off:].split(b"\n", 1)[0]
    if nxt and seq_of(nxt) == want_seq:
        return data[:off + len(nxt)], lines + [nxt]
    return prefix, lines


def cycle_entry_gate(zero, per_source, cycle, findings):
    """B4's third clause: every source's heartbeat age at the cycle start must be <=60 s.

    Section 15.3.1: "at the start of every cycle, before the canary challenge is issued, the
    verifier checks every source's heartbeat age (host mono= prefix) - age >60 s = FAIL, attempt
    halted, no challenge issued". The challenge record carries `zero_mono`, the instant the cycle
    started, so the age the gate would have measured is decidable: the source's last line at or
    before that instant.

    A challenge that exists with a source already past 60 s is the finding: the gate that should
    have refused it did not run, or ran against a different clock. This is the entry bound only;
    the stricter in-cycle bound is HEARTBEAT-GAP and HEARTBEAT-STALE.
    """
    if zero is None:
        return
    for src in SOURCES:
        rec = per_source.get(src)
        if rec is None:
            continue                      # missing or unparseable: already a named FAIL above
        last = None
        for r in rec["recs"]:
            if r["mono"] > zero:
                break
            last = r
        if last is None:
            findings.add("CYCLE-START-AGE", src,
                         f"cycle {cycle} starts at mono={zero:.3f} and {src} has no line at or "
                         f"before it; B4's cycle-entry gate allows 60 s and refuses the "
                         f"challenge before it is issued")
            continue
        age = zero - last["mono"]
        if age > CYCLE_START_MAX_S:
            findings.add("CYCLE-START-AGE", src,
                         f"cycle {cycle} starts at mono={zero:.3f} with {src}'s heartbeat "
                         f"{age:.1f}s old (last line seq={last['seq']} at "
                         f"mono={last['mono']:.3f}); B4's cycle-entry gate allows 60 s before "
                         f"the challenge and the challenge was issued anyway")


def check_cycles(logs_dir, reply_dir, per_source, findings, logs_only):
    """Every countdown cycle: a challenge, a reply, and a reply that matches the log."""
    challenges = []
    for path in sorted(logs_dir.iterdir()):
        m = CHALLENGE.match(path.name)
        if m:
            challenges.append((int(m.group(1)), path))
    challenges.sort()
    if not challenges:
        if logs_only:
            return 0
        findings.add("CYCLE-MISSING", "-",
                     f"no challenge-*.json in {logs_dir}: section 15.3's countdown test left no "
                     f"verdict for this lane, so B1's check has nothing to read. A lane with live "
                     f"logs and no cycle verdict is not a lane that passed B1")
        return 0

    prev_zero, prev_cycle = None, None
    prev = {}          # source -> (cycle, seq) of the last cycle that reported it
    for cycle, path in challenges:
        try:
            chal = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            findings.add("CYCLE-SCHEMA", "-", f"{path.name} is not readable JSON: {exc}")
            continue
        if not isinstance(chal, dict):
            findings.add("CYCLE-SCHEMA", "-", f"{path.name} is not a JSON object")
            continue
        if chal.get("cycle") != cycle:
            findings.add("CYCLE-SCHEMA", "-", f"{path.name} says cycle={chal.get('cycle')!r}")
        zero = chal.get("zero_mono")
        if not isinstance(zero, (int, float)):
            findings.add("CYCLE-SCHEMA", "-", f"{path.name} has no numeric zero_mono")
            zero = None
        canaries = chal.get("canaries")
        if not isinstance(canaries, dict):
            findings.add("CYCLE-SCHEMA", "-", f"{path.name} has no canaries object")
            canaries = {}
        cycle_entry_gate(zero, per_source, cycle, findings)
        absent = [s for s in SOURCES if s not in canaries]
        if absent:
            findings.add("CHALLENGE-INCOMPLETE", "-",
                         f"{path.name} carries no canary for {', '.join(absent)}; every one of the "
                         f"eight is challenged every cycle (B2, B7)")
        if prev_zero is not None and zero is not None:
            gap = zero - prev_zero
            if gap < CYCLE_MIN_S - 0.001:
                findings.add("CYCLE-INTERVAL", "-",
                             f"cycle {cycle} starts {gap:.1f}s after cycle {prev_cycle}; B5 makes "
                             f"every cycle after the first 60-600 s, and this is under the floor")
            elif gap > CYCLE_MAX_S + 0.001:
                findings.add("CYCLE-INTERVAL", "-",
                             f"cycle {cycle} starts {gap:.1f}s after cycle {prev_cycle}; B5 makes "
                             f"every cycle after the first 60-600 s, and this is over the ceiling")
        if zero is not None:
            prev_zero = zero
        prev_cycle = cycle

        reply_p = reply_dir / f"reply-{cycle}.json" if reply_dir is not None else None
        if reply_p is None or not reply_p.is_file():
            where = str(reply_dir) if reply_dir is not None else "no replies directory found"
            findings.add("REPLY-MISSING", "-",
                         f"cycle {cycle} has no reply-{cycle}.json ({where}); section 15.3 asks for "
                         f"the last five lines of every log within 60 s or the lane is halted")
            continue
        try:
            reply = json.loads(reply_p.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            findings.add("REPLY-SCHEMA", "-", f"{reply_p.name} is not readable JSON: {exc}")
            continue
        sources = reply.get("sources") if isinstance(reply, dict) else None
        if not isinstance(sources, dict):
            findings.add("REPLY-SCHEMA", "-", f"{reply_p.name} has no sources object")
            continue

        for src in SOURCES:
            rec = per_source.get(src)
            if rec is None:
                continue        # already a named FAIL above; no cascade onto the cycles
            entry = sources.get(src)
            if not isinstance(entry, dict):
                findings.add("REPLY-SCHEMA", src,
                             f"{reply_p.name} does not report {src}; every one of the eight is "
                             f"reported every cycle")
                continue
            seq, off, lines = entry.get("seq"), entry.get("off"), entry.get("lines")
            if not isinstance(seq, int) or not isinstance(off, int) or not isinstance(lines, list):
                findings.add("REPLY-SCHEMA", src,
                             f"{reply_p.name} {src} needs integer seq, integer off and a lines list")
                continue

            prefix, plines = bounded_prefix(rec["data"], off, seq)
            if prefix is None:
                findings.add("PREFIX-MISMATCH", src,
                             f"{reply_p.name} reports off={off} but {src}.log holds "
                             f"{len(rec['data'])} bytes")
                continue
            want = min(REPLY_LINES, len(plines))
            got = [str(x) for x in lines]
            if len(got) != want:
                findings.add("PREFIX-MISMATCH", src,
                             f"{reply_p.name} reports {len(got)} line(s) where the bounded prefix "
                             f"holds {len(plines)}; section 15.3 asks for the last five")
            else:
                have = [l.decode("utf-8", "replace") for l in plines[-want:]] if want else []
                diff = [i for i in range(want) if got[i] != have[i]]
                if diff:
                    i = diff[0]
                    findings.add("PREFIX-MISMATCH", src,
                                 f"{reply_p.name} line {i + 1} of {want} differs from the log's "
                                 f"byte-bounded prefix at seq={seq}: fabricated or stale (B6)")
            if plines:
                last = seq_of(plines[-1])
                if last is not None and last != seq:
                    findings.add("SEQ-MISMATCH", src,
                                 f"{reply_p.name} reports seq={seq} but the prefix's last line is "
                                 f"seq={last}")

            canary = canaries.get(src)
            if isinstance(canary, dict):
                mode, nonce = canary.get("mode"), str(canary.get("nonce") or "")
                if mode == "inband":
                    if nonce and nonce not in prefix.decode("utf-8", "replace"):
                        findings.add("CANARY-MISSING", src,
                                     f"cycle {cycle}'s nonce for {src} is not in the reported "
                                     f"prefix; the reply did not come from a live read (B7)")
                elif mode == "sidecar":
                    side = canary.get("sidecar_seq")
                    if isinstance(side, int) and seq < side:
                        findings.add("SIDECAR-BEHIND", src,
                                     f"{reply_p.name} reports seq={seq}, behind the cycle {cycle} "
                                     f"sidecar snapshot at seq={side} (B7)")
                else:
                    findings.add("CYCLE-SCHEMA", src,
                                 f"cycle {cycle} gives {src} canary mode {mode!r}; want inband or "
                                 f"sidecar")

            before = prev.get(src)
            if before is not None and seq <= before[1]:
                findings.add("NOT-ADVANCING", src,
                             f"cycle {cycle} reports seq={seq}, not past cycle {before[0]}'s "
                             f"seq={before[1]}; a source whose seq does not advance between cycles "
                             f"is capture-dead (B4, section 15.3.1)")
            prev[src] = (cycle, seq)
    return len(challenges)


def resolve(run_dir, reply_dir):
    """(logs_dir, run_id, reply_dir) from whatever the caller pointed at."""
    run = Path(run_dir).resolve()
    if not run.is_dir():
        raise CantRun(f"--run-dir {run} is not a directory")
    logs = None
    if any((run / f"{s}.log").is_file() for s in SOURCES):
        logs = run
    elif (run / "logs").is_dir():
        inner = sorted(p for p in (run / "logs").iterdir() if p.is_dir())
        if any((run / "logs" / f"{s}.log").is_file() for s in SOURCES):
            logs = run / "logs"
        elif len(inner) == 1:
            logs = inner[0]
        elif inner:
            raise CantRun(f"{run}/logs holds {len(inner)} run directories "
                          f"({', '.join(p.name for p in inner[:4])}); pass the run's own directory")
    if logs is None:
        raise CantRun(f"no <source>.log for any of the eight sources in {run} or {run}/logs")
    run_id = logs.name
    if reply_dir:
        candidates = [Path(reply_dir)]
    else:
        candidates = [run / "replies" / run_id,
                      logs.parent.parent / "replies" / run_id,
                      logs.parent / "replies" / run_id,
                      run / "replies"]
    found = next((p for p in candidates if p.is_dir()), None)
    return logs, run_id, found


def analyse(logs_dir, reply_dir, logs_only):
    findings = Findings()
    per_source = {src: read_source(logs_dir, src, findings) for src in SOURCES}
    attempt_start, attempt_end = end_age(per_source, findings)
    cycles = check_cycles(logs_dir, reply_dir, per_source, findings, logs_only)
    return findings, per_source, attempt_start, attempt_end, cycles


def report(run_id, logs_dir, reply_dir, per_source, attempt_start, attempt_end, cycles, findings,
           as_json):
    if as_json:
        print(json.dumps({
            "check": ID,
            "run": run_id,
            "logs_dir": str(logs_dir),
            "reply_dir": str(reply_dir) if reply_dir else None,
            "attempt_span_s": (round(attempt_end - attempt_start, 3)
                               if attempt_end is not None else None),
            "cycles": cycles,
            "pass": not findings,
            "findings": [{"code": c, "source": s, "detail": d} for c, s, d in findings.items],
            "sources": {s: (None if r is None else {
                "lines": len(r["recs"]),
                "first_seq": r["recs"][0]["seq"],
                "last_seq": r["recs"][-1]["seq"],
                "codes": findings.codes_for(s),
            }) for s, r in per_source.items()},
        }, indent=2, sort_keys=True))
        return

    for src in SOURCES:
        rec = per_source[src]
        if rec is None:
            print(f"MISSING src={src}")
            continue
        recs = rec["recs"]
        gaps = [b["mono"] - a["mono"] for a, b in zip(recs, recs[1:])]
        age = (attempt_end - recs[-1]["mono"]) if attempt_end is not None else 0.0
        codes = findings.codes_for(src)
        print(f"{'BAD ' if codes else 'OK  '} src={src} lines={len(recs)} "
              f"seq={recs[0]['seq']}..{recs[-1]['seq']} max_gap={(max(gaps) if gaps else 0):.1f}s "
              f"end_age={age:.1f}s" + (f" codes={','.join(codes)}" if codes else ""))


def main(argv):
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("--run-dir", default=None,
                    help="the lane's log directory (or the directory holding logs/ and replies/)")
    ap.add_argument("--reply-dir", default=None, help="where reply-<n>.json files are")
    ap.add_argument("--logs-only", action="store_true",
                    help="decide only from the eight logs; report that the cycle verdict was "
                         "not checked")
    ap.add_argument("--selftest", action="store_true",
                    help="build a lane per planted violation and prove each named FATAL fires")
    ap.add_argument("--json", action="store_true", help="one JSON object instead of lines")
    ap.add_argument("-h", "--help", action="store_true")
    args, unknown = ap.parse_known_args(argv)
    if args.help:
        print(__doc__)
        return 0
    if unknown:
        print(f"FATAL {ID} unknown argument(s): {' '.join(unknown)}", file=sys.stderr)
        return 2

    if args.selftest:
        return selftest()

    if not args.run_dir:
        print(f"FATAL {ID} --run-dir is required (or --selftest); this check decides a lane's "
              f"artefacts, not this repository's tree", file=sys.stderr)
        return 2

    try:
        logs_dir, run_id, reply_dir = resolve(args.run_dir, args.reply_dir)
    except CantRun as exc:
        print(f"FATAL {ID} cannot decide: {exc}", file=sys.stderr)
        return 2

    findings, per_source, attempt_start, attempt_end, cycles = analyse(
        logs_dir, reply_dir, args.logs_only)

    if not args.json:
        for code, src, detail in findings.items:
            print(f"FATAL {ID} {code} src={src} {detail}", file=sys.stderr)

    report(run_id, logs_dir, reply_dir, per_source, attempt_start, attempt_end, cycles, findings,
           args.json)

    if findings:
        if not args.json:
            print(f"FAIL {ID} run={run_id} {len(findings.counts)} violation(s): "
                  f"{', '.join(findings.codes())}", file=sys.stderr)
        return 1
    if not args.json:
        note = (" cycles not checked (--logs-only): the countdown verdict is NOT decided"
                if args.logs_only else f" cycles={cycles}")
        print(f"PASS {ID} run={run_id} sources=8 span={attempt_end - attempt_start:.1f}s{note}")
    return 0


SCENARIOS = (
    # name, expected exit, the exact set of codes it must produce
    ("clean", 0, set()),
    ("missing", 1, {"SOURCE-MISSING"}),
    ("dead", 1, {"HEARTBEAT-STALE"}),
    # stalled freezes dmesg from t=60, so cycle 3 (t=124) also sees a 64 s heartbeat age at its
    # start: the in-cycle gap and B4's cycle-entry gate both fire on the same freeze.
    ("stalled", 1, {"HEARTBEAT-GAP", "NOT-ADVANCING", "CYCLE-START-AGE"}),
    ("gap", 1, {"SEQ-GAP"}),
    ("prefix", 1, {"PREFIX-MISMATCH"}),
    ("canary", 1, {"CANARY-MISSING"}),
    ("noreply", 1, {"REPLY-MISSING"}),
    ("nocycle", 1, {"CYCLE-MISSING"}),
    ("slow", 1, {"CYCLE-INTERVAL"}),
    # B4's cycle-entry gate, planted on its own: loki is silent from t=20 and resumes at t=130,
    # and the second cycle starts at t=124. At that zero_mono loki's heartbeat is 104 s old, so
    # the gate that must refuse the challenge before it is issued is what fires. HEARTBEAT-GAP
    # comes with it, because the same 110 s silence is the in-cycle bound; CYCLE-START-AGE alone
    # is not reachable on these artefacts, which is the plan's own statement that 15 s is the
    # stricter bound. This source is alive again by the attempt's end, so HEARTBEAT-STALE does
    # not fire: the finding is about the entry instant, not the end of the attempt.
    ("cyclestale", 1, {"CYCLE-START-AGE", "HEARTBEAT-GAP"}),
    ("overrun", 1, {"CYCLE-INTERVAL"}),
)


def selftest():
    """One lane per planted violation, each proving its own named FATAL, then one clean pass."""
    builder = Path(__file__).resolve().parent / "fixtures" / "mk_logtest_lane.py"
    if not builder.is_file():
        print(f"FATAL {ID} selftest needs {builder}; it is the fixture builder", file=sys.stderr)
        return 2
    bad = 0
    with tempfile.TemporaryDirectory(prefix="logtest-selftest-") as tmp:
        for name, want_exit, want_codes in SCENARIOS:
            out = Path(tmp) / name
            build = subprocess.run([sys.executable, str(builder), "--out", str(out),
                                    "--scenario", name], capture_output=True, text=True)
            if build.returncode != 0:
                print(f"SELFTEST {name}: fixture builder failed rc={build.returncode}\n"
                      f"{build.stdout}{build.stderr}", file=sys.stderr)
                bad += 1
                continue
            run_dir = out / "logs" / "run-1"
            child = subprocess.run([sys.executable, str(__file__), "--run-dir", str(run_dir)],
                                   capture_output=True, text=True)
            got_codes = {ln.split()[2] for ln in child.stderr.splitlines()
                         if ln.startswith(f"FATAL {ID} ")}
            ok = child.returncode == want_exit and got_codes == want_codes
            bad += 0 if ok else 1
            print(f"--- scenario {name}: want exit {want_exit} codes {sorted(want_codes) or '-'}")
            for line in child.stdout.splitlines():
                print(f"    {line}")
            for line in child.stderr.splitlines():
                print(f"    {line}")
            print(f"    => {'OK' if ok else 'WRONG'} exit={child.returncode} "
                  f"codes={sorted(got_codes) or '-'}")
    total = len(SCENARIOS)
    if bad:
        print(f"SELFTEST FAIL {bad} of {total} scenarios did not behave as planted",
              file=sys.stderr)
        return 1
    print(f"SELFTEST PASS {total} of {total} scenarios: every named FATAL fired on its own "
          f"planted violation, and the clean lane exited 0")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Exception as exc:                      # a crash is a failure to decide, never a pass
        print(f"FATAL {ID} check crashed: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(2)
