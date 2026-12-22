#!/usr/bin/env python3
"""The attempt's log agent (other party, §15.7 cross-party rule).

Polls `announce/<run>` every 2 s, acks each announce line on the branch,
scans every log branch for halt patterns and pushes alerts immediately, and
answers the §15.3 countdown: every `challenge-<n>.json` the verifier writes in
the lane's log directory gets a `reply-<n>.json` carrying, per source, the
`seq` and byte `off` of its last reported line plus the last five lines
verbatim, the challenge's epoch, and whether that cycle's nonce is in the
prefix it reported.

It does not grade itself (§15.1: the reader does not grade).  Its per-cycle
observation goes to `logagent-state.json` in the run's out dir, and the
verifier — the single writer of `verdict.json` — merges it into the verdict.
It never writes the announce file, never writes a log branch, and never runs a
lane.
"""
import argparse
import json
import os
import re
import signal
import socket
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gitutil import (BranchWriter, fetch_to_ref, iso, ls_remote, mono, read_blob,
                     remote_ref)
from layout import Layout

HARD = 15.0          # heartbeat age that is already a FAIL (§15.3.1)
REPLY_LINES = 5      # §15.3: last 5 lines of every log, byte for byte
PAYLOAD_STALL = 15.0  # heartbeat alive, payload frozen = STALLED_PIPE (§15.3.3)
STOP = False

PATTERNS = [
    ("panic", re.compile(r"Kernel panic|Oops|BUG: unable", re.I)),
    ("anr", re.compile(r"am_anr|ANR in|FATAL EXCEPTION", re.I)),
    ("oom", re.compile(r"lowmemorykiller|Out of memory|oom-kill", re.I)),
    ("reset", re.compile(r"cpu_reset|guest_errors|guest reset", re.I)),
    ("tombstone", re.compile(r"tombstone", re.I)),
]
HALT_KINDS = {"panic", "anr", "oom", "reset", "tombstone"}
PREFIX = re.compile(r"^seq=\S+ off=\S+ ts=\S+ mono=\S+ src=\S+ ")


def parse_utc(s):
    from datetime import datetime, timezone
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc)


def on_term(signum, frame):
    global STOP
    STOP = True


def line_field(line, key):
    m = re.search(key + r"=([^\s]+)", line)
    return m.group(1) if m else None


class LogAgent:
    def __init__(self, cfg):
        self.cfg = cfg
        self.run = cfg["run"]
        self.sources = cfg["sources"]
        self.repo = cfg["logagent_repo"]
        self.origin = cfg["origin"]
        self.L = Layout(cfg)
        self.announce_branch = self.L.announce
        self.verdict_branch = self.L.verdict
        self.halt_branch = self.L.halt
        self.halt_tip = None
        self.halt_info = {}
        self.halt_checks = []
        self.halt_latency = None
        self.prev = {}
        self.cycle_prev_tip = {}
        self.announce_tip = None
        self.announce_bytes = b""
        self.ack_bytes = b""
        self.announce_seen = []
        self.ack_seen = []
        self.announce_notes = []
        self.alerts = []
        self.alerts_bytes = b""
        self.alert_seq = 0
        self.scanned = {}
        self.pending = {}
        self.correlated = {}
        self.cycle = 0
        self.last_verdict = None
        self.verdict_tip = None
        self.force = None
        self.replies_dir = cfg.get("replies_dir")
        self.answered = set()
        self.state_path = os.path.join(cfg.get("out") or ".", "logagent-state.json")
        self.reply_notes = []
        self.no_replies = False
        self.forge_lines = False
        self.stale_epoch = False
        self.bypass = {"verdict": "UNANNOUNCED-CANNOT-PROVE", "threat_model": "accidental",
                       "hits": [], "reason": "not scanned yet"}

    # ---------- branch io ----------
    def push_alerts(self):
        w = BranchWriter(self.repo, self.verdict_branch, "logagent", "logagent@verifier.local")
        r = w.commit({"alerts.jsonl": self.alerts_bytes},
                     f"alerts {self.run} seq={self.alert_seq} mono={mono():.3f}")
        if not r["ok"]:
            print(f"INFRA_FAIL alerts-push stderr={r['stderr']}", flush=True)
        return r

    def publish_state(self, verdict):
        """This log agent's per-cycle observation, for the verifier to merge.

        The verifier is the single writer of `verdict.json` (§15.3.2: the
        verifier writes the challenge files and the verdict; the log agent
        writes replies and alerts).  This file is the reader's half of the
        verdict, and it stays local to the party that owns both processes.
        """
        path = self.state_path
        tmp = path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(verdict, f, indent=2, sort_keys=True)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
        return {"ok": True, "sha": None}

    def push_ack(self):
        w = BranchWriter(self.repo, self.L.ack, "logagent", "logagent@verifier.local")
        r = w.commit({"ack.jsonl": self.ack_bytes}, f"ack {self.run} n={len(self.ack_seen)}")
        if not r["ok"]:
            print(f"INFRA_FAIL ack-push stderr={r['stderr']}", flush=True)
        return r

    # ---------- halt ref (§15.8 halt record, §15.9 own ref) ----------
    def read_halt(self, refs):
        if not self.halt_branch:
            return
        ref = f"refs/heads/{self.halt_branch}"
        tip = refs.get(ref)
        if not tip:
            self.halt_info = {"present": False}
            return
        if tip == self.halt_tip:
            return
        sha = fetch_to_ref(self.repo, self.halt_branch, remote_ref(self.halt_branch))
        if not sha:
            return
        first_seen = iso()
        data = read_blob(self.repo, sha, "halt.jsonl") or b""
        lines = [l for l in data.decode().splitlines() if l.strip()]
        self.halt_info = {"present": True, "tip": sha, "first_seen_utc": first_seen,
                          "records": len(lines)}
        if not lines:
            return
        try:
            rec = json.loads(lines[-1])
        except ValueError:
            self.halt_checks.append("FAIL HALT_RECORD_UNPARSEABLE")
            return
        alert = next((a for a in self.alerts if a.get("seq") == rec.get("alert_seq")), None)
        if alert is None:
            self.halt_checks.append(
                f"FAIL HALT_RECORD_NO_ALERT alert_seq={rec.get('alert_seq')} "
                f"(the halt cites an alert this log agent never pushed)")
            self.halt_info.update({"halt_utc": rec.get("halt_utc"), "claimed_latency_s": rec.get("halt_latency_s")})
            return
        halt_utc, alert_utc = rec.get("halt_utc"), alert.get("utc")
        lat = round((parse_utc(halt_utc) - parse_utc(alert_utc)).total_seconds(), 3)
        self.halt_latency = lat
        self.halt_info.update({"halt_utc": halt_utc, "alert_utc": alert_utc,
                               "claimed_latency_s": rec.get("halt_latency_s"),
                               "measured_latency_s": lat,
                               "verdict_tip": rec.get("verdict_tip")})
        if rec.get("alert_utc") and rec["alert_utc"] != alert_utc:
            self.halt_checks.append(f"FAIL HALT_RECORD_ALERT_MISMATCH cited={rec['alert_utc']} actual={alert_utc}")
        if parse_utc(halt_utc) < parse_utc(alert_utc):
            self.halt_checks.append(
                f"FAIL HALT_RECORD_BACKDATED halt_utc={halt_utc} alert_utc={alert_utc} "
                f"(a halt cannot precede the alert that caused it)")
        elif parse_utc(halt_utc) > parse_utc(first_seen):
            self.halt_checks.append(
                f"FAIL HALT_RECORD_IN_THE_FUTURE halt_utc={halt_utc} first_seen_utc={first_seen}")
        try:
            if abs(float(rec.get("halt_latency_s")) - lat) > 0.05:
                self.halt_checks.append(
                    f"FAIL HALT_LATENCY_MISMATCH claimed={rec.get('halt_latency_s')} measured={lat}")
        except (TypeError, ValueError):
            self.halt_checks.append("FAIL HALT_LATENCY_MISSING")
        if lat > 15.0:
            self.halt_checks.append(f"FAIL HALT_TOO_LATE halt_latency_s={lat}")

    # ---------- alerts ----------
    def alert(self, source, seq, kind, severity, line_utc=None, action_id=None, note=""):
        self.alert_seq += 1
        rec = {"seq": self.alert_seq, "utc": iso(), "mono": mono(), "source": source,
               "log_seq": seq, "pattern": kind, "action_id": action_id,
               "severity": severity, "line_utc": line_utc, "note": note}
        self.alerts.append(rec)
        self.alerts_bytes += (json.dumps(rec, sort_keys=True) + "\n").encode()
        print(f"ALERT {json.dumps(rec, sort_keys=True)}", flush=True)
        self.push_alerts()
        return rec

    # ---------- announce ----------
    def handle_announce(self, refs):
        ref = f"refs/heads/{self.announce_branch}"
        tip = refs.get(ref)
        if not tip:
            self.announce_notes.append("FAIL missing-branch announce/%s" % self.run)
            return
        if tip == self.announce_tip:
            return
        sha = fetch_to_ref(self.repo, self.announce_branch, remote_ref(self.announce_branch))
        if not sha:
            return
        a = read_blob(self.repo, sha, "announce.jsonl") or b""
        if not a.startswith(self.announce_bytes):
            self.announce_notes.append("FAIL announce-rewritten (earlier bytes changed on announce.jsonl)")
        new = a[len(self.announce_bytes):].decode().splitlines()
        for ln in new:
            try:
                rec = json.loads(ln)
            except ValueError:
                self.announce_notes.append("FAIL announce-unparseable line")
                continue
            for f in ("action_id", "actor", "announce_utc", "exact_command", "expected_effect"):
                if f not in rec:
                    self.announce_notes.append(f"FAIL announce-missing-field {f} action_id={rec.get('action_id')}")
            self.announce_seen.append(rec)
            ack = {"action_id": rec["action_id"], "ack_utc": iso(), "ack_mono": mono()}
            self.ack_seen.append(ack)
            self.ack_bytes += (json.dumps(ack, sort_keys=True) + "\n").encode()
            eff = rec.get("expected_effect") or {}
            self.pending[rec["action_id"]] = {
                "deadline": time.monotonic() + float(eff.get("window_s") or 30),
                "source": eff.get("source"), "pattern": eff.get("pattern"),
                "announce_utc": rec.get("announce_utc"), "correlated": False}
        if new:
            self.push_ack()
        self.announce_bytes = a
        self.announce_tip = sha

    def check_correlations(self):
        for aid, p in list(self.pending.items()):
            if p["correlated"]:
                continue
            if p["source"] and p["pattern"]:
                data = self.scanned.get(p["source"], {}).get("bytes", b"").decode(errors="replace")
                hit = None
                for ln in data.splitlines():
                    if p["pattern"] in ln and (line_field(ln, "ts") or "") >= (p["announce_utc"] or ""):
                        hit = ln
                        break
                if hit:
                    p["correlated"] = True
                    lat = None
                    try:
                        lat = round((parse_utc(line_field(hit, "ts")) -
                                     parse_utc(p["announce_utc"])).total_seconds(), 3)
                    except (TypeError, ValueError):
                        pass
                    self.correlated[aid] = {"action_id": aid, "latency_s": lat,
                                            "source": p["source"], "pattern": p["pattern"]}
                    continue
            if time.monotonic() > p["deadline"]:
                p["correlated"] = True
                self.correlated[aid] = {"action_id": aid, "latency_s": None,
                                        "source": p["source"], "pattern": p["pattern"],
                                        "missed": True}
                self.alert(p["source"] or "-", 0, "CORRELATION_MISSING", "halt",
                           line_utc=None, action_id=aid,
                           note=f"expected {p['pattern']} within window")

    # ---------- log scan ----------
    def scan_logs(self, refs):
        for src in self.sources:
            branch = f"logs/{self.run}/{src}"
            tip = refs.get(f"refs/heads/{branch}")
            if not tip or tip == self.scanned.get(src, {}).get("tip"):
                continue
            sha = fetch_to_ref(self.repo, branch, remote_ref(branch))
            if not sha:
                continue
            data = read_blob(self.repo, sha, f"{src}.log") or b""
            old = self.scanned.get(src, {}).get("bytes", b"")
            if not data.startswith(old):
                self.scanned[src] = {"tip": sha, "bytes": data, "rewritten": True}
                continue
            for ln in data[len(old):].decode(errors="replace").splitlines():
                payload = PREFIX.sub("", ln)
                for kind, rx in PATTERNS:
                    if rx.search(payload):
                        seq = int(line_field(ln, "seq") or 0)
                        aid = None
                        for a in self.announce_seen:
                            if (a.get("expected_effect") or {}).get("pattern") and \
                               (a["expected_effect"]["pattern"] in ln):
                                aid = a["action_id"]
                        self.alert(src, seq, kind, "halt" if kind in HALT_KINDS else "warn",
                                   line_utc=line_field(ln, "ts"), action_id=aid)
                        break
            self.scanned[src] = {"tip": sha, "bytes": data}

    # ---------- bypass scan (§15.5 rule 6) ----------
    def bypass_scan(self):
        pgid_file = self.cfg.get("lane_pgid_file")
        exempt = self.cfg.get("exempt_cmdlines", [])
        uids = set(self.cfg.get("operator_uids", []))
        try:
            pgid = int(open(pgid_file).read().strip())
        except (OSError, ValueError):
            self.bypass = {"verdict": "UNANNOUNCED-CANNOT-PROVE", "threat_model": "accidental",
                           "hits": [], "reason": "no lane pgid recorded"}
            return self.bypass
        hits = []
        for entry in os.listdir("/proc"):
            if not entry.isdigit():
                continue
            pid = int(entry)
            try:
                if os.getpgid(pid) != pgid:
                    continue
                st = open(f"/proc/{pid}/status").read().splitlines()
                uid = int([l for l in st if l.startswith("Uid:")][0].split()[1])
                if uids and uid not in uids:
                    continue
                comm = open(f"/proc/{pid}/comm").read().strip()
                cmd = open(f"/proc/{pid}/cmdline", "rb").read().replace(b"\0", b" ").decode(errors="replace").strip()
                if any(n in cmd for n in exempt) or comm in exempt:
                    continue
                env = open(f"/proc/{pid}/environ", "rb").read().split(b"\0")
                if not any(e.startswith(b"ACTION_ID=") for e in env):
                    hits.append({"pid": pid, "uid": uid, "comm": comm, "cmd": cmd[:200]})
            except (OSError, IndexError, ValueError):
                continue
        self.bypass = {"verdict": "CLEAN" if not hits else "UNANNOUNCED",
                       "threat_model": "accidental", "hits": hits, "pgid": pgid}
        return self.bypass

    # ---------- §15.3 challenge / reply ----------
    def reply_for(self, cycle, chal):
        """The reply for one challenge: last five lines of every log, byte-bounded.

        `off` is the byte offset of the record's last reported line — the
        plan's prose, which Moos ruled normative on 2026-12-22 (its sample
        code slices `data[:off]`, i.e. treats it as the line's end; the prose
        is what this follows).
        """
        sources = {}
        for src in self.sources:
            path = os.path.join(self.cfg["log_dir"], f"{src}.log")
            try:
                data = open(path, "rb").read()
            except OSError:
                sources[src] = {"seq": 0, "off": 0, "lines": [], "canary_seen": False,
                                "note": "no log file to read"}
                continue
            body = data[:-1] if data.endswith(b"\n") else data
            start = body.rfind(b"\n") + 1
            last = body[start:]
            lines = body.split(b"\n")[-REPLY_LINES:]
            m = re.match(rb"^seq=(\d+) ", last)
            seq = int(m.group(1)) if m else 0
            nonce = ((chal.get("canaries") or {}).get(src) or {}).get("nonce") or ""
            sources[src] = {"seq": seq, "off": start,
                            "lines": [l.decode("utf-8", "replace") for l in lines],
                            "canary_seen": bool(nonce) and nonce.encode() in body[:start + len(last)]}
        epoch = chal.get("epoch")
        if self.stale_epoch:
            epoch = f"{epoch}-stale"
        reply = {"run": self.run, "cycle": cycle, "epoch": epoch,
                 "reply_utc": iso(), "reply_mono": mono(), "sources": sources}
        if self.forge_lines:
            # test only: one line of one source does not match the log, which is
            # exactly what the verifier's byte-bounded prefix must catch
            first = self.sources[0]
            if sources[first]["lines"]:
                sources[first]["lines"][-1] = sources[first]["lines"][-1] + " FORGED"
        return reply

    def answer_challenges(self):
        """Answer every challenge that has no reply yet, atomically, ASAP."""
        if self.no_replies or not self.replies_dir:
            return
        try:
            names = sorted(os.listdir(self.cfg["log_dir"]))
        except OSError:
            return
        for name in names:
            m = re.match(r"^challenge-(\d+)\.json$", name)
            if not m:
                continue
            cycle = int(m.group(1))
            if cycle in self.answered:
                continue
            path = os.path.join(self.cfg["log_dir"], name)
            try:
                chal = json.load(open(path))
            except (OSError, ValueError) as exc:
                self.reply_notes.append(f"FAIL challenge-unreadable {name}: {exc}")
                self.answered.add(cycle)
                continue
            reply = self.reply_for(cycle, chal)
            os.makedirs(self.replies_dir, exist_ok=True)
            out = os.path.join(self.replies_dir, f"reply-{cycle}.json")
            tmp = out + ".tmp"
            with open(tmp, "w") as f:
                json.dump(reply, f, indent=2, sort_keys=True)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, out)
            self.answered.add(cycle)
            lag = round(mono() - float(chal.get("zero_mono") or mono()), 3)
            print(f"REPLY cycle={cycle} sources={len(reply['sources'])} lag_s={lag}", flush=True)

    # ---------- cycle ----------
    def cycle_run(self, refs):
        inj = os.path.join(self.cfg["work"], "inject-verdict.txt")
        if os.path.exists(inj):
            val = open(inj).read().strip()
            if val in ("FAIL", "STALLED_PIPE", "LOG_BRANCH_STALLED", "PASS", "INFRA_FAIL"):
                self.force = val
            os.unlink(inj)
        self.cycle += 1
        checks = []
        per_source, liveness, branches = {}, {}, {}
        now = time.monotonic()
        expected_party = {f"refs/heads/{r}" for r in self.L.refs()}
        present_party = {r for r in refs if r.split("refs/heads/")[-1].split("/")[0]
                         in (self.L.owner, self.L.log_agent)}
        for r in sorted(expected_party - present_party):
            checks.append("FAIL missing-ref " + r.split("refs/heads/")[-1])
        for r in sorted(present_party - expected_party):
            checks.append("FAIL extra-ref " + r.split("refs/heads/")[-1])
        checks.extend(self.halt_checks)
        self.halt_checks = []
        expected = {f"refs/heads/logs/{self.run}/{s}" for s in self.sources}
        present = {r for r in refs if r.startswith(f"refs/heads/logs/{self.run}/")}
        for r in sorted(expected - present):
            checks.append("FAIL missing-branch " + r.split("refs/heads/")[-1])
        for r in sorted(present - expected):
            checks.append("FAIL extra-branch " + r.split("refs/heads/")[-1])
        stalled = False
        pipe_stalled = False
        for src in self.sources:
            branch = f"logs/{self.run}/{src}"
            tip = refs.get(f"refs/heads/{branch}")
            if not tip:
                liveness[src] = {"heartbeat_age_s": None, "alive": False}
                branches[src] = {"tip": None, "tip_mono_age_s": None, "last_seq": 0, "advancing": False}
                continue
            if tip != self.scanned.get(src, {}).get("tip"):
                sha = fetch_to_ref(self.repo, branch, remote_ref(branch))
                if sha:
                    data = read_blob(self.repo, sha, f"{src}.log") or b""
                    self.scanned[src] = {"tip": sha, "bytes": data}
            data = self.scanned.get(src, {}).get("bytes", b"")
            text = data.decode(errors="replace")
            lines = text.splitlines()
            last_seq = int(line_field(lines[-1], "seq") or 0) if lines else 0
            hb_age = None
            if lines:
                m = line_field(lines[-1], "mono")
                hb_age = round(now - float(m), 3) if m else None
            alive = hb_age is not None and hb_age <= HARD
            liveness[src] = {"heartbeat_age_s": hb_age, "alive": alive}
            prev_seq = self.prev.get(src, {}).get("last_seq", last_seq)
            advancing = self.cycle_prev_tip.get(src) != tip
            branches[src] = {"tip": tip, "tip_mono_age_s": hb_age, "last_seq": last_seq,
                             "advancing": advancing}
            # append-only on the branch: a shrink or a rewritten earlier line
            if not text.startswith(self.prev.get(src, {}).get("text", "")):
                old = self.prev.get(src, {}).get("text", "")
                off = next((i for i, (a, b) in enumerate(zip(old, text)) if a != b),
                           min(len(old), len(text)))
                line_no = old[:off].count("\n") + 1
                checks.append(f"FAIL REWRITTEN_LINE src={src} line={line_no} offset={off}")
            elif len(text) < len(self.prev.get(src, {}).get("text", "")):
                checks.append(f"FAIL line-count-decreased src={src}")
            if not alive:
                checks.append(f"FAIL CAPTURE_DEAD src={src} heartbeat_age_s={hb_age}")
            if not advancing:
                stalled = True
                checks.append(f"FAIL LOG_BRANCH_STALLED src={src} tip={tip[:12]} unchanged two cycles")
            # payload frozen while capture claims alive = STALLED_PIPE
            hb_line = lines[-1] if lines else ""
            cap_alive = line_field(hb_line, "capture_alive")
            payload_ts = None
            for ln in reversed(lines):
                if " HEARTBEAT " not in ln:
                    payload_ts = line_field(ln, "mono")
                    break
            if cap_alive == "1" and payload_ts is not None and now - float(payload_ts) > PAYLOAD_STALL:
                pipe_stalled = True
                checks.append(f"STALLED_PIPE src={src} payload_frozen_s={round(now - float(payload_ts), 1)}")
            per_source[src] = {
                "latency_s": round(now - float(payload_ts), 3) if payload_ts else None,
                "advance_seq": last_seq - prev_seq, "heartbeat_age_s": hb_age, "bytes": len(data)}
            self.prev[src] = {"last_seq": last_seq, "text": text, "bytes": data, "tip": tip}
            self.cycle_prev_tip[src] = tip

        # acks
        ack_latency = {}
        late = 0
        for a in self.announce_seen:
            aid = a["action_id"]
            acks = [k for k in self.ack_seen if k["action_id"] == aid]
            if not acks:
                age = time.time() - 0
                late += 1
                continue
            lat = None
            try:
                from datetime import datetime, timezone
                p = lambda s: datetime.strptime(s, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc)
                lat = round((p(acks[0]["ack_utc"]) - p(a["announce_utc"])).total_seconds(), 3)
            except (KeyError, ValueError):
                pass
            if lat is None:
                continue
            ack_latency[aid] = lat
            if lat > 5.0:
                late += 1
                checks.append(f"FAIL late-ack action_id={aid} ack_latency_s={lat}")
        if self.announce_notes:
            checks.extend(self.announce_notes)
            self.announce_notes = []
        bypass = self.bypass_scan()
        if bypass["verdict"] != "CLEAN":
            hits = ",".join(f"{h['pid']}:{h['comm']}" for h in bypass["hits"]) or bypass.get("reason", "")
            checks.append(f"FAIL bypass-scan {bypass['verdict']} hits={hits}")

        if any(c.startswith("FAIL") for c in checks):
            verdict = "FAIL"
        elif stalled:
            verdict = "LOG_BRANCH_STALLED"
        elif pipe_stalled:
            verdict = "STALLED_PIPE"
        else:
            verdict = "PASS"
        if self.force:
            verdict = self.force
            checks.append(f"INJECTED verdict={verdict} (test-only, halts the owner's harness)")
            self.force = None
        v = {"cycle": self.cycle, "verdict": verdict, "checks": checks,
             "reader_party": self.L.log_agent, "role": "log agent observation (the verifier "
             "merges this into verdict.json)",
             "per_source": per_source, "ack_latency_s": ack_latency,
             "late_ack_count": late,
             "max_ack_latency_s": max(ack_latency.values()) if ack_latency else None,
             "bypass_scan": bypass, "log_liveness": liveness, "log_branches": branches,
             "announce_branch": {"tip": self.announce_tip,
                                 "last_action_id": self.announce_seen[-1]["action_id"] if self.announce_seen else None,
                                 "acks": len(self.ack_seen), "late_ack_count": late},
             "verdict_branch": {"tip": self.verdict_tip, "last_alert_seq": self.alert_seq,
                                "halt_latency_s": self.halt_latency},
             "halt_ref": {"ref": self.halt_branch, "tip": self.halt_info.get("tip"),
                          "records": self.halt_info.get("records"),
                          "halt_utc": self.halt_info.get("halt_utc"),
                          "alert_utc": self.halt_info.get("alert_utc"),
                          "halt_latency_s": self.halt_latency,
                          "claimed_latency_s": self.halt_info.get("claimed_latency_s")},
             "verifier_party": "moos", "verifier_host": socket.gethostname(),
             "clock_offset_ms": 0.0, "mono": mono(), "utc": iso()}
        self.last_verdict = v
        if verdict != "PASS":
            # alert first: the owner halts on the alert, and the halt record must
            # carry the alert's timestamp, not a verdict that arrived after it
            self.alert("-", 0, f"VERDICT_{verdict}", "halt", line_utc=None,
                       note="; ".join(checks)[:400])
        self.publish_state(v)
        print(f"VERDICT cycle={self.cycle} {verdict} checks={len(checks)}", flush=True)
        return v


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--force-verdict", default=None)
    ap.add_argument("--cycles", type=int, default=0)
    ap.add_argument("--no-replies", action="store_true",
                    help="test only: never answer a challenge (the verifier must fail the lane)")
    ap.add_argument("--forge-lines", action="store_true",
                    help="test only: answer with a line that is not in the log")
    ap.add_argument("--stale-epoch", action="store_true",
                    help="test only: answer the challenge with an epoch that is not current")
    a = ap.parse_args()
    signal.signal(signal.SIGTERM, on_term)
    cfg = json.load(open(os.path.join(a.work, "config.json")))
    agent = LogAgent(cfg)
    agent.force = a.force_verdict
    agent.no_replies = a.no_replies
    agent.forge_lines = a.forge_lines
    agent.stale_epoch = a.stale_epoch
    next_cycle = time.monotonic() + 2.0
    while not STOP:
        refs = ls_remote(cfg["origin"])
        agent.answer_challenges()
        agent.handle_announce(refs)
        agent.read_halt(refs)
        agent.scan_logs(refs)
        agent.check_correlations()
        if time.monotonic() >= next_cycle:
            agent.cycle_run(refs)
            if a.cycles and agent.cycle >= a.cycles:
                break
            next_cycle = time.monotonic() + cfg["cycle_s"]
        time.sleep(cfg["poll_s"])
    print(json.dumps({"cycles": agent.cycle, "last_verdict": (agent.last_verdict or {}).get("verdict")}))


if __name__ == "__main__":
    main()
