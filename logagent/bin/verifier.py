#!/usr/bin/env python3
"""The countdown verifier (§15.3): LLM-free, one cycle at a time.

A cycle, in the plan's terms:

  1. opens on a zero the harness can see: `zero_mono` is written into
     `logs/<run>/challenge-<n>.json`, so the owner's harness reads the
     countdown instead of being told about it.  First cycle at 1 s; every
     later cycle opens exactly `interval` after the previous zero, with
     `interval` drawn from [cycle_min, cycle_max] = [60, 600] s (B5).
  2. cycle-start liveness gate (§15.3.1): every source's last line is at most
     60 s old, measured on the host `mono=` prefix, before any challenge.
  3. a nonce canary per source:
       host sources  -> in-band: `CANARY <nonce>` goes into that source's
                        canary input, the forwarder emits it into
                        `<source>.log` with seq/off like any other line;
       guest sources -> sidecar: (seq, off, sha256(last line)) at canary time.
  4. the challenge is written, then the agent's reply is waited for
     (60 s, §15.3) and checked: byte-bounded prefix, seq, nonce in the
     reported prefix / seq at or past the sidecar, heartbeat age, canary to
     report latency, epoch, and advancement since the previous cycle.
  5. the cycle closes on `verdict.json` pushed to the verdict ref, which is
     where the owner's harness reads it.  A FAIL pushes its halt alert
     first, so the owner halts on the alert and never on a later verdict.

Two bounds are enforced, not assumed: the interval is drawn inside the band,
and the measured zero-to-zero gap is checked on every cycle, so a cycle body
that runs long is a named CYCLE-OVERRUN instead of a silent drift.

Local only.  No network, no credential, no QEMU.
"""
import argparse
import hashlib
import json
import os
import random
import re
import secrets
import signal
import socket
import sys
import time
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gitutil import (BranchWriter, fetch_to_ref, iso, ls_remote, mono, read_blob,
                     remote_ref)
from layout import Layout

SOURCES = ("serial-hvc1", "logcat", "dmesg", "tombstone-anr",
           "qemu", "actions", "heartbeat", "loki")
GUEST = ("logcat", "dmesg")          # §15.3: sidecar, in-band only if proven harmless

HEARTBEAT_MAX_S = 15.0               # §15.3 tiered latency, hard cap
CYCLE_START_MAX_S = 60.0             # §15.3.1 cycle-entry gate
CANARY_WAIT_S = 5.0                  # §15.3: canary must be in the actual log by then
CYCLE_MIN_S = 60.0                   # B5
CYCLE_MAX_S = 600.0                  # B5 upper bound: a violation, not a soft timeout
REPLY_TIMEOUT_S = 60.0               # §15.3: no reply in 60 s = FAIL
REPLY_LINES = 5                      # §15.3: last 5 lines of every log
LINE = re.compile(r"^seq=(\d+) off=(\d+) ts=(\S+) mono=(-?\d+(?:\.\d+)?) src=(\S+)(?: (.*))?$")

STOP = False


def on_term(signum, frame):
    global STOP
    STOP = True


class RealClock:
    def now(self):
        return time.monotonic()

    def sleep(self, seconds):
        end = self.now() + max(0.0, seconds)
        while not STOP and self.now() < end:
            time.sleep(min(0.05, max(0.0, end - self.now())))


def parse_utc(s):
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc)


def seq_of(raw):
    m = LINE.match(raw.decode("utf-8", "replace"))
    return int(m.group(1)) if m else None


def snapshot(path):
    """(bytes, [ (seq, off, mono, text) ]) of one log, or (b'', []) when absent."""
    try:
        data = open(path, "rb").read()
    except OSError:
        return b"", []
    recs = []
    pos = 0
    for raw in data.split(b"\n"):
        if raw == b"":
            continue
        m = LINE.match(raw.decode("utf-8", "replace"))
        if m:
            recs.append({"seq": int(m.group(1)), "off": int(m.group(2)),
                         "mono": float(m.group(4)), "text": raw})
        pos += len(raw) + 1
    return data, recs


def bounded_prefix(data, off, want_seq):
    """The log as the reply says it saw it: (prefix bytes, prefix lines) or (None, None).

    The plan's reply prose calls `off` the byte offset of its last reported
    line (the record's start); its sample verifier slices `data[:off]`, which
    only holds if `off` is that line's end.  Moos ruled the prose normative
    (2026-12-22), so this reads `off` as the record's start and nothing else.
    """
    if off < 0 or off >= len(data):
        return None, None
    head = data[:off]
    lines = head.split(b"\n")
    if lines and lines[-1] == b"":
        lines.pop()
    last = data[off:].split(b"\n", 1)[0]
    if not last or seq_of(last) != want_seq:
        return None, None
    return data[:off + len(last)], lines + [last]


def interval_findings(zeros, cycle_min, cycle_max):
    """B5 over a list of cycle zeros: (code, detail) for each out-of-band gap."""
    out = []
    for prev, cur in zip(zeros, zeros[1:]):
        gap = cur - prev
        if gap < cycle_min - 0.001:
            out.append(("CYCLE-INTERVAL",
                        f"cycle starts {gap:.1f}s after the previous one; B5 makes every cycle "
                        f"after the first {cycle_min:g}-{cycle_max:g} s"))
        elif gap > cycle_max + 0.001:
            out.append(("CYCLE-OVERRUN",
                        f"cycle starts {gap:.1f}s after the previous one, past B5's "
                        f"{cycle_max:g} s upper bound: the previous cycle body ran long"))
    return out


class Verifier:
    def __init__(self, cfg, opts, clock=None):
        self.cfg = cfg
        self.opts = opts
        self.clock = clock or RealClock()
        self.run = cfg["run"]
        self.sources = list(cfg.get("sources") or SOURCES)
        self.logs = cfg["log_dir"]
        self.replies = cfg["replies_dir"]
        self.in_dir = cfg["in_dir"]
        self.repo = cfg["logagent_repo"]
        self.L = Layout(cfg)
        self.epoch = cfg.get("epoch") or f"{self.run}-e1"
        self.cycle = 0
        self.prev_zero = None
        self.prev_seq = {}
        self.records = []
        self.reply_timeout = opts.reply_timeout
        self.cur_zero = None

    # ---------- small io ----------
    def write_json(self, path, obj):
        tmp = path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(obj, f, indent=2, sort_keys=True)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)

    def log_agent_state(self):
        """The log agent's own per-cycle observation, if it has written one."""
        path = os.path.join(self.cfg.get("out") or ".", "logagent-state.json")
        try:
            return json.load(open(path))
        except (OSError, ValueError):
            return None

    def append_alert(self, rec):
        """Append one alert to the verdict ref, re-reading on a race with the log agent."""
        for _ in range(4):
            refs = ls_remote(self.repo, ["refs/heads/" + self.L.verdict])
            tip = refs.get("refs/heads/" + self.L.verdict)
            if tip:
                tip = fetch_to_ref(self.repo, self.L.verdict, remote_ref(self.L.verdict)) or tip
            data = (read_blob(self.repo, tip, "alerts.jsonl") if tip else b"") or b""
            body = data + (json.dumps(rec, sort_keys=True) + "\n").encode()
            w = BranchWriter(self.repo, self.L.verdict, "verifier", "verifier@logagent.local")
            r = w.commit({"alerts.jsonl": body}, f"alert {self.run} {rec.get('pattern')}")
            if r["ok"]:
                return r
            self.clock.sleep(0.15)
        return r

    def push_verdict(self, v):
        path = os.path.join(self.cfg.get("out") or ".", "verdict.json")
        self.write_json(path, v)
        data = open(path, "rb").read()
        w = BranchWriter(self.repo, self.L.verdict, "verifier", "verifier@logagent.local")
        return w.commit({"verdict.json": data},
                        f"verdict {self.run} cycle={v['cycle']} {v['verdict']}")

    # ---------- canaries ----------
    def canary_input(self, src):
        return os.path.join(self.in_dir, f"{src}.canary")

    def inject_canary(self, src, nonce):
        path = self.canary_input(src)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a") as f:
            f.write(f"CANARY {nonce}\n")
            f.flush()
            os.fsync(f.fileno())

    def wait_canary(self, src, nonce):
        deadline = self.clock.now() + CANARY_WAIT_S
        while self.clock.now() < deadline:
            data, _ = snapshot(os.path.join(self.logs, f"{src}.log"))
            if nonce.encode() in data:
                return True
            self.clock.sleep(0.1)
        return False

    # ---------- one cycle ----------
    def open_cycle(self):
        self.cycle += 1
        zero = self.clock.now()
        checks = []
        if self.prev_zero is not None:
            for code, detail in interval_findings([self.prev_zero, zero],
                                                  self.opts.enforce_min, self.opts.enforce_max):
                checks.append(f"{code} {detail}")
        self.prev_zero = zero
        self.cur_zero = zero

        # §15.3.1 cycle-entry gate: no challenge against a source already dead
        for src in self.sources:
            _, recs = snapshot(os.path.join(self.logs, f"{src}.log"))
            if not recs:
                checks.append(f"CAPTURE-DEAD-AT-CYCLE-START src={src} no line in "
                              f"{src}.log")
                continue
            age = zero - recs[-1]["mono"]
            if age > CYCLE_START_MAX_S:
                checks.append(f"CAPTURE-DEAD-AT-CYCLE-START src={src} heartbeat_age_s="
                              f"{age:.1f} > {CYCLE_START_MAX_S:g}")

        canaries = {}
        for src in self.sources:
            data, recs = snapshot(os.path.join(self.logs, f"{src}.log"))
            nonce = secrets.token_hex(8)
            mode = "sidecar" if src in GUEST else "inband"
            write_mono = self.clock.now()
            entry = {"nonce": nonce, "mode": mode, "write_mono": write_mono,
                     "sidecar_seq": recs[-1]["seq"] if recs else 0,
                     "sidecar_off": len(data),
                     "sidecar_sha256": (hashlib.sha256(recs[-1]["text"]).hexdigest()
                                        if recs else "")}
            if mode == "inband":
                if src in self.opts.drop_canary:
                    entry["injected"] = False
                else:
                    self.inject_canary(src, nonce)
                    landed = self.wait_canary(src, nonce)
                    entry["injected"] = landed
                    if not landed:
                        checks.append(f"CANARY-NOT-INJECTED src={src} the canary never reached "
                                      f"{src}.log within {CANARY_WAIT_S:g}s; the reply cannot "
                                      f"carry a live-read proof for this source")
            canaries[src] = entry

        challenge = {"cycle": self.cycle, "zero_mono": round(zero, 3), "epoch": self.epoch,
                     "verifier_pid": os.getpid(), "verifier_host": socket.gethostname(),
                     "canaries": canaries}
        self.write_json(os.path.join(self.logs, f"challenge-{self.cycle}.json"), challenge)
        return challenge, checks

    def wait_reply(self):
        path = os.path.join(self.replies, f"reply-{self.cycle}.json")
        t0 = self.clock.now()
        while self.clock.now() - t0 <= self.reply_timeout:
            try:
                size = os.path.getsize(path)
            except OSError:
                size = 0
            if size > 0:
                self.clock.sleep(0.05)
                try:
                    if os.path.getsize(path) == size:
                        return path, self.clock.now()
                except OSError:
                    pass
            self.clock.sleep(0.05)
        return None, None

    def check_reply(self, challenge, path, seen_mono):
        """(codes, per_source, reply): every named finding for this reply."""
        codes, per_source, by_source = [], {}, {}
        try:
            reply = json.loads(open(path).read())
        except (OSError, ValueError) as exc:
            return [f"REPLY-UNPARSEABLE {path}: {exc}"], per_source, {}
        if not isinstance(reply, dict) or not isinstance(reply.get("sources"), dict):
            return [f"REPLY-SCHEMA {path} has no sources object"], per_source, {}
        if reply.get("epoch") != challenge["epoch"]:
            codes.append(f"EPOCH-STALE reply epoch={reply.get('epoch')!r} challenge "
                         f"epoch={challenge['epoch']!r}: the reply is answering a different "
                         f"epoch than the one it was challenged on")

        def add(src, code, detail):
            codes.append(f"{code} src={src} {detail}")
            by_source.setdefault(src, []).append(code)

        for src in self.sources:
            entry = reply["sources"].get(src)
            if not isinstance(entry, dict):
                add(src, "REPLY-INCOMPLETE",
                    f"{path.name} does not report {src}; every one of the eight is reported "
                    f"every cycle")
                continue
            seq, off, lines = entry.get("seq"), entry.get("off"), entry.get("lines")
            if not isinstance(seq, int) or not isinstance(off, int) or not isinstance(lines, list):
                add(src, "REPLY-SCHEMA", "needs integer seq, integer off and a lines list")
                continue
            data, recs = snapshot(os.path.join(self.logs, f"{src}.log"))
            if not recs:
                add(src, "CAPTURE-DEAD", "no parseable line at reply time")
                continue
            prefix, plines = bounded_prefix(data, off, seq)
            if prefix is None:
                add(src, "PREFIX-MISMATCH",
                    f"off={off} is not the start of a line whose seq is {seq} in {src}.log "
                    f"({len(data)} bytes)")
                per_source[src] = {"reported_seq": seq, "off": off, "ok": False}
                continue
            want = min(REPLY_LINES, len(plines))
            have = [l.decode("utf-8", "replace") for l in plines[-want:]]
            got = [str(x) for x in lines]
            if len(got) != want or got != have:
                diff = next((i for i in range(min(len(got), len(have))) if got[i] != have[i]), None)
                add(src, "PREFIX-MISMATCH",
                    f"reply line {None if diff is None else diff + 1} of {want} differs from the "
                    f"log's byte-bounded prefix at seq={seq}: fabricated or stale (B6)")
                per_source[src] = {"reported_seq": seq, "off": off, "ok": False}
                continue
            canary = challenge["canaries"][src]
            if canary["mode"] == "inband":
                if canary["nonce"] not in prefix.decode("utf-8", "replace"):
                    add(src, "CANARY-MISSING",
                        f"cycle {self.cycle}'s nonce is not in the reported prefix: the reply did "
                        f"not come from a live read (B7)")
            elif seq < canary["sidecar_seq"]:
                add(src, "SIDECAR-BEHIND",
                    f"reports seq={seq}, behind the cycle {self.cycle} sidecar snapshot at "
                    f"seq={canary['sidecar_seq']} (B7)")
            age = self.clock.now() - recs[-1]["mono"]
            if age > HEARTBEAT_MAX_S:
                add(src, "HEARTBEAT-DEAD", f"heartbeat_age_s={age:.1f} > {HEARTBEAT_MAX_S:g}")
            latency = round(seen_mono - canary["write_mono"], 3)
            if latency > HEARTBEAT_MAX_S:
                add(src, "CANARY-LATENCY",
                    f"canary->report {latency:.1f}s > {HEARTBEAT_MAX_S:g}s")
            before = self.prev_seq.get(src)
            if before is not None and seq <= before:
                add(src, "NOT-ADVANCING",
                    f"reports seq={seq}, not past cycle {self.cycle - 1}'s seq={before}: "
                    f"capture-dead (B4/§15.3.1)")
            self.prev_seq[src] = seq
            per_source[src] = {"reported_seq": seq, "off": off, "lines": want,
                               "latency_s": latency, "heartbeat_age_s": round(age, 3),
                               "live_bytes_past_report": len(data) - len(prefix),
                               "ok": not by_source.get(src)}
        return codes, per_source, reply

    def cycle_run(self):
        challenge, checks = self.open_cycle()
        path, seen = self.wait_reply()
        per_source, reply = {}, None
        if path is None:
            checks.append(f"NO-REPLY cycle {self.cycle} left no reply-{self.cycle}.json within "
                          f"{self.reply_timeout:g}s; §15.3 asks for the last five lines of every "
                          f"log or the lane is halted")
        else:
            reply_checks, per_source, reply = self.check_reply(challenge, path, seen)
            checks.extend(reply_checks)

        state = self.log_agent_state() or {}
        agent_checks = [c for c in (state.get("checks") or []) if str(c).startswith("FAIL")]
        if state.get("verdict") == "FAIL" and not agent_checks:
            agent_checks = ["FAIL log-agent verdict FAIL without a named check"]
        verdict = "FAIL" if (checks or agent_checks) else "PASS"
        v = {
            "cycle": self.cycle, "verdict": verdict, "checks": checks,
            "epoch": self.epoch, "zero_mono": round(challenge["zero_mono"], 3),
            "reply_seen_mono": round(seen, 3) if seen else None,
            "reply_timeout_s": self.reply_timeout,
            "cycle_band_s": [self.opts.cycle_min, self.opts.cycle_max],
            "enforced_band_s": [self.opts.enforce_min, self.opts.enforce_max],
            "per_source": per_source,
            "canaries": {s: {"mode": c["mode"], "injected": c.get("injected")}
                         for s, c in challenge["canaries"].items()},
            "reply_epoch": (reply or {}).get("epoch"),
            "log_agent": {"state": "present" if state else "absent",
                          "checks": agent_checks,
                          "halt_latency_s": (state.get("verdict_branch") or {}).get("halt_latency_s"),
                          "last_cycle": state.get("cycle")},
            "verdict_branch": {"halt_latency_s": (state.get("verdict_branch") or {}).get("halt_latency_s")},
            "log_branches": state.get("log_branches"),
            "announce_branch": state.get("announce_branch"),
            "bypass_scan": state.get("bypass_scan"),
            "verifier_party": "moos", "verifier_host": socket.gethostname(),
            "mono": mono(), "utc": iso(),
        }
        if verdict != "PASS":
            self.append_alert({"seq": 0, "utc": iso(), "mono": mono(), "source": "-",
                               "log_seq": 0, "pattern": "VERDICT_FAIL", "action_id": None,
                               "severity": "halt", "line_utc": None,
                               "note": f"cycle {self.cycle}: "
                                       + "; ".join(checks + agent_checks)[:400]})
        r = self.push_verdict(v)
        self.records.append({"cycle": self.cycle, "verdict": verdict, "checks": checks,
                             "verdict_pushed": r["ok"], "tip": r["sha"]})
        self.write_json(os.path.join(self.cfg.get("out") or ".", f"cycle-{self.cycle}.json"),
                        dict(v, verdict_pushed=r["ok"]))
        print(f"VERDICT cycle={self.cycle} {verdict} checks={len(checks)} "
              f"pushed={r['ok']}", flush=True)
        return v

    def draw_interval(self):
        lo, hi = self.opts.cycle_min, self.opts.cycle_max
        if hi <= lo:
            return lo
        return round(random.uniform(lo, hi), 3)

    def run_cycles(self):
        """Every later cycle opens exactly `interval` after the previous zero.

        The next zero is scheduled from the previous zero, not from the end of
        the cycle body: a body that runs long therefore pushes the next zero
        past the band and is a named CYCLE-OVERRUN, instead of a slow drift
        that a "sleep(interval) after the body" schedule would hide.
        """
        while not STOP and (not self.opts.cycles or self.cycle < self.opts.cycles):
            if self.cycle == 0:
                self.clock.sleep(self.opts.first_cycle_s)
            else:
                target = self.prev_zero + self.draw_interval()
                self.clock.sleep(max(0.0, target - self.clock.now()))
            v = self.cycle_run()
            if v["verdict"] != "PASS":
                return v
            if self.opts.body_delay:
                self.clock.sleep(self.opts.body_delay)
        return self.records[-1] if self.records else {"verdict": "PASS", "cycle": 0}


# ---------- selftest: the bounds, on a fake clock ----------
class FakeClock(RealClock):
    def __init__(self):
        self.t = 0.0

    def now(self):
        return self.t

    def sleep(self, seconds):
        self.t += max(0.0, seconds)


def selftest():
    """B5 on a fake clock: both ends of the band, and the drift the band forbids."""
    cases = [
        ("in-band", [0.0, 60.0, 600.0, 900.0], 60.0, 600.0, []),
        ("too-fast", [0.0, 29.0], 60.0, 600.0, ["CYCLE-INTERVAL"]),
        ("too-slow", [0.0, 601.0], 60.0, 600.0, ["CYCLE-OVERRUN"]),
        ("both", [0.0, 12.0, 700.0], 60.0, 600.0, ["CYCLE-INTERVAL", "CYCLE-OVERRUN"]),
        ("narrowed", [0.0, 65.0], 60.0, 60.0, ["CYCLE-OVERRUN"]),
    ]
    bad = 0
    for name, zeros, lo, hi, want in cases:
        got = [c for c, _ in interval_findings(zeros, lo, hi)]
        ok = got == want
        bad += 0 if ok else 1
        print(f"{'OK  ' if ok else 'WRONG'} {name}: zeros={zeros} band=[{lo:g},{hi:g}] "
              f"got={got or '-'} want={want or '-'}")
    # the band itself is refused when it is outside B5
    for lo, hi in ((29.0, 600.0), (60.0, 601.0), (60.0, 59.0)):
        ok = not band_ok(lo, hi)
        bad += 0 if ok else 1
        print(f"{'OK  ' if ok else 'WRONG'} band [{lo:g},{hi:g}] refused")
    print(f"SELFTEST {'PASS' if not bad else 'FAIL'} {5 + 3 - bad} of 8")
    return 0 if not bad else 1


def band_ok(lo, hi):
    return CYCLE_MIN_S - 0.001 <= lo <= hi <= CYCLE_MAX_S + 0.001


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--cycles", type=int, default=0, help="stop after N cycles (0 = until stopped)")
    ap.add_argument("--first-cycle-s", type=float, default=1.0, help="§15.3: first cycle 1 s")
    ap.add_argument("--cycle-min", type=float, default=CYCLE_MIN_S)
    ap.add_argument("--cycle-max", type=float, default=CYCLE_MAX_S)
    ap.add_argument("--reply-timeout", type=float, default=REPLY_TIMEOUT_S)
    ap.add_argument("--enforce-min", type=float, default=CYCLE_MIN_S,
                    help="B5's lower bound as enforced; a proof may narrow it, the plan's is 60")
    ap.add_argument("--enforce-max", type=float, default=CYCLE_MAX_S,
                    help="B5's upper bound as enforced; a proof may narrow it, the plan's is 600")
    ap.add_argument("--body-delay", type=float, default=0.0,
                    help="test only: hold the cycle body open, to prove the B5 upper bound")
    ap.add_argument("--drop-canary", action="append", default=[],
                    help="test only: do not inject the canary for this source")
    ap.add_argument("--no-cycles", action="store_true",
                    help="test only: run no countdown at all (the pre-machinery state)")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()

    if a.selftest:
        return selftest()
    if not band_ok(a.cycle_min, a.cycle_max):
        print(f"FAIL verifier config: cycle band [{a.cycle_min:g},{a.cycle_max:g}]s is outside "
              f"B5's {CYCLE_MIN_S:g}-{CYCLE_MAX_S:g}s; refusing to run a countdown that cannot "
              f"be in bounds", flush=True)
        return 2
    if a.enforce_min > a.enforce_max or a.enforce_min < 0:
        print("FAIL verifier config: the enforced B5 bounds are not a band", flush=True)
        return 2
    if a.reply_timeout <= 0 or a.first_cycle_s < 0:
        print("FAIL verifier config: reply timeout and first-cycle delay must be positive",
              flush=True)
        return 2

    signal.signal(signal.SIGTERM, on_term)
    cfg = json.load(open(os.path.join(a.work, "config.json")))
    v = Verifier(cfg, a)
    if a.no_cycles:
        print("VERIFIER no-cycles: no countdown is being run (test-only)", flush=True)
        while not STOP:
            time.sleep(0.2)
        return 0
    v.run_cycles()
    print(json.dumps({"cycles": v.cycle, "records": v.records}, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:                       # a crash is a failure to decide
        print(f"FAIL verifier crashed: {type(exc).__name__}: {exc}", flush=True)
        sys.exit(2)
