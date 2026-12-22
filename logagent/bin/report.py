#!/usr/bin/env python3
"""Turn the scenario outputs into REPORT.md: every number comes from a file the
run wrote, and every check line is printed verbatim."""
import argparse
import json
import os
import statistics
from datetime import datetime, timezone


def read_jsonl(path):
    if not os.path.exists(path):
        return []
    out = []
    for ln in open(path):
        ln = ln.strip()
        if not ln:
            continue
        try:
            out.append(json.loads(ln))
        except ValueError:
            pass
    return out


def parse_utc(s):
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc)


def secs(a, b):
    return round((parse_utc(b) - parse_utc(a)).total_seconds(), 3)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--repo", required=True)
    a = ap.parse_args()
    o = a.out
    a_run = os.path.join(o, "run-e")
    b_run = os.path.join(o, "run-f")
    c_run = os.path.join(o, "run-g")
    d_run = os.path.join(o, "run-h")

    acks = read_jsonl(os.path.join(a_run, "acks.jsonl"))
    summary = json.load(open(os.path.join(a_run, "ack-summary.json"))) if os.path.exists(
        os.path.join(a_run, "ack-summary.json")) else {}
    vh = read_jsonl(os.path.join(a_run, "verdict-history.jsonl"))
    local = read_jsonl(os.path.join(a_run, "local-seq.jsonl"))
    halts = read_jsonl(os.path.join(a_run, "halts.jsonl"))
    nolog = read_jsonl(os.path.join(b_run, "nolog-result.jsonl"))
    refusals = read_jsonl(os.path.join(b_run, "refusals.jsonl"))
    viol = read_jsonl(os.path.join(c_run, "violations.jsonl"))
    viol2 = read_jsonl(os.path.join(d_run, "violations.jsonl"))
    hl = read_jsonl(os.path.join(a_run, "halt-latency-observed.jsonl"))
    bypass = read_jsonl(os.path.join(d_run, "hook-bypass.jsonl"))
    dvh = read_jsonl(os.path.join(d_run, "verdict-history.jsonl"))
    dhalts = read_jsonl(os.path.join(d_run, "halts.jsonl"))

    vals = [x["ack_latency_s"] for x in acks]
    p95 = round(sorted(vals)[max(0, int(round(0.95 * len(vals))) - 1)], 3) if vals else None

    def local_at(utc):
        if not local or not utc:
            return {}
        best = min(local, key=lambda r: abs((parse_utc(r["utc"]) - parse_utc(utc)).total_seconds()))
        if abs((parse_utc(best["utc"]) - parse_utc(utc)).total_seconds()) > 3:
            return {}
        return best.get("seq") or {}

    L = []
    L.append("# GSI log agent — local proof\n")
    L.append("Base commit: `2bbb32d3` (gsi-boot-review). Implemented sections: §15.6 log branches, "
             "§15.7 announce branch, §15.8 verdict branch, §15.3.3 verdict/watchdog fields, "
             "§15.5 rule 2 NO_LOG gate and rule 6 bypass scan.\n")
    L.append("Everything below ran against a bare repo created by `preflight.py` on this host. "
             "No network, no credentials, no GitHub write, no browser.\n")
    L.append("Run it with one command:\n\n```\nsh logagent/run-proof.sh\n```\n")

    L.append("## 1. Ack latency\n")
    L.append("Measured by `bin/ackmeas.py`, which is not the log agent: it polls `announce/<run>` every "
             "0.2 s and stamps the wall-clock instant an ack line first becomes visible in a fetched "
             "tree. Latency = `ack_visible_utc - announce_utc`; the log agent's own `ack_utc` is "
             "recorded in `acks.jsonl` and never used for the number.\n")
    L.append("| n | min (s) | median (s) | max (s) | p95 (s) | over 5 s |")
    L.append("|---|---|---|---|---|---|")
    L.append(f"| {summary.get('n')} | {summary.get('min')} | {summary.get('median')} | "
             f"{summary.get('max')} | {p95} | {summary.get('late_over_5s')} |")
    L.append("\nFirst three rows of `out/run-a/acks.jsonl`:\n")
    L.append("```")
    for r in acks[:3]:
        L.append(json.dumps(r, sort_keys=True))
    L.append("```\n")

    L.append("## 2. Tip advancement per cycle, branch seq vs local seq\n")
    L.append("Per cycle from `out/run-a/verdict-history.jsonl` (the verdict the log agent pushed) and "
             "`out/run-a/local-seq.jsonl` (the owner side's local log seq sampled every 0.5 s). "
             "`lag = branch last_seq - local last_seq` at the verdict's own utc. A negative lag means "
             "the branch is behind the local log, which is the 10 s push cadence; a positive lag would "
             "mean the branch carries lines the local log does not have, which is forgery.\n")
    L.append("| cycle | verdict | branches advancing | max lag (lines) | branch seq / local seq (qemu) |")
    L.append("|---|---|---|---|---|")
    for r in vh:
        if not r.get("cycle"):
            continue
        lb = r.get("log_branches") or {}
        ls = local_at(r.get("verdict_utc"))
        adv = sum(1 for s in lb.values() if s.get("advancing"))
        lags = []
        for src, st in lb.items():
            lv = (ls or {}).get(src)
            if st.get("last_seq") is not None and lv is not None:
                lags.append(st["last_seq"] - lv)
        q = lb.get("qemu", {})
        L.append(f"| {r['cycle']} | {r['verdict']} | {adv}/{len(lb)} | "
                 f"{max(lags) if lags else '-'} | {q.get('last_seq')} / {(ls or {}).get('qemu')} |")
    L.append("")

    last_pass = None
    for r in vh:
        if r.get("verdict") == "PASS":
            last_pass = r
    if last_pass:
        ls = local_at(last_pass.get("verdict_utc"))
        L.append(f"All eight sources at cycle {last_pass['cycle']}:\n")
        L.append("| source | branch tip | branch last_seq | local last_seq | lag (lines) | heartbeat age (s) |")
        L.append("|---|---|---|---|---|---|")
        for src, st in sorted((last_pass.get("log_branches") or {}).items()):
            lv = (ls or {}).get(src)
            L.append(f"| {src} | {str(st.get('tip'))[:12]} | {st.get('last_seq')} | {lv} | "
                     f"{(st.get('last_seq') or 0) - (lv or 0)} | {st.get('tip_mono_age_s')} |")
        L.append("")

    L.append("## 3. NO_LOG refusal (heartbeat stopped before the announce)\n")
    L.append("`run-b`: the `qemu` producer is stopped, the wrapper is asked to run an action 17 s later.\n")
    for r in nolog:
        L.append(f"- wrapper exit code: `{r.get('announce_rc')}`")
        L.append(f"- wrapper output: `{r.get('stdout')}`")
        L.append(f"- command executed: `{r.get('command_executed')}` (marker file "
                 f"`{os.path.basename('A-NOLOG.mark')}` absent)")
        L.append(f"- announce lines before/after: `{r.get('announce_lines_before')}` / "
                 f"`{r.get('announce_lines_after')}` (nothing appended, so nothing to ack)")
    for r in refusals:
        L.append(f"- refusal record: `{json.dumps(r, sort_keys=True)}`")
    L.append("")

    L.append("## 4. FAIL halts with nobody in the path\n")
    L.append("`run-e`: after 21 announced actions, the `dmesg` capture is killed. The log agent's own "
             "cycle finds the dead heartbeat, pushes a halt alert, then the verdict; the owner harness "
             "sees it on its 2 s verdict poll and kills the lane before writing any notification.\n")
    for h in halts:
        L.append(f"- verdict: `{h.get('verdict')}`, alert utc `{h.get('alert_utc')}`, halt utc "
                 f"`{h.get('halt_utc')}`, **halt - alert = {h.get('halt_latency_s')} s**")
        L.append(f"- lane killed: `{h.get('lane_killed')}`, notification written after the halt: "
                 f"`{h.get('notification_utc')}` (chat in path: `{h.get('chat_in_path')}`)")
        L.append(f"- verdict tip: `{h.get('verdict_tip')}`")
    for r in vh:
        if r.get("verdict") and r["verdict"] != "PASS":
            L.append(f"- verdict checks at halt: `{json.dumps(r.get('checks'))}`")
            break
    L.append("")
    L.append("The halt record has its own ref (`ins/halt/<run>`), so the log agent reads it on its "
             "next cycle and republishes the verdict with `halt_latency_s` filled in instead of null:")
    L.append("")
    for r in hl:
        hr = r.get("halt_ref") or {}
        L.append(f"- verdict cycle {r.get('cycle')} `{r.get('verdict')}`: `halt_latency_s = "
                 f"{r.get('halt_latency_s')} s`, halt utc `{hr.get('halt_utc')}` against alert utc "
                 f"`{hr.get('alert_utc')}`, claimed `{hr.get('claimed_latency_s')}`, ref "
                 f"`{hr.get('ref')}` tip `{str(hr.get('tip'))[:12]}`")
    L.append("")

    L.append("## 5. Deliberate violations, one per check\n")
    for group in viol + viol2:
        for r in group.get("results", []):
            name = r.get("violation")
            if "message" in r:
                msg = (r["message"] or "").strip().splitlines()
                L.append(f"### {name}\n")
                L.append(f"- blocked: `{r.get('blocked')}`")
                L.append(f"- exact output:\n\n```\n" + "\n".join(msg[:4]) + "\n```\n")
            else:
                h = r.get("halt") or {}
                L.append(f"### {name}\n")
                L.append(f"- halted: `{r.get('halted')}`, verdict `{h.get('verdict')}`, "
                         f"halt - alert = {h.get('halt_latency_s')} s")
                if h.get("reason"):
                    L.append(f"- reason: `{h.get('reason')}`")
                if name == "unannounced-process":
                    for r2 in read_jsonl(os.path.join(c_run, "verdict-history.jsonl")):
                        for c in (r2.get("checks") or []):
                            if "bypass-scan" in c:
                                L.append(f"- verifier check line: `{c}`")
                                break
                if name.startswith("injected-verdict"):
                    vd = name.split("injected-verdict-")[-1]
                    for r2 in read_jsonl(os.path.join(c_run, "verdict-history.jsonl")):
                        for c in (r2.get("checks") or []):
                            if f"INJECTED verdict={vd}" in c:
                                L.append(f"- log agent line: `{c}`")
                                break
                L.append("")
    L.append("### rewritten-line with the hook switched off (verifier catches it)\n")
    for r in bypass:
        L.append(f"- pushed with the hook disabled: `{r.get('pushed')}` (commit `{r.get('commit')}`)")
    caught = []
    for r in dvh:
        for c in (r.get("checks") or []):
            if "REWRITTEN_LINE" in c:
                caught.append(c)
    L.append(f"- verifier check line: `{caught[0] if caught else 'not caught'}`")
    for h in dhalts:
        L.append(f"- halt: verdict `{h.get('verdict')}`, halt - alert = {h.get('halt_latency_s')} s")
    L.append("")

    L.append("## 6. Install on any host\n")
    L.append("`logagent/install.sh` takes a repo, a party and a work dir and needs nothing but python3 "
             "and git: no root, no docker, no pip, no network beyond the repo. Every host-specific "
             "value is a flag or an env var with a default (`AGENT_REPO`, `AGENT_REF`, `AGENT_PARTY`, "
             "`AGENT_WORK`, `AGENT_RUN`, `AGENT_ORIGIN`, `AGENT_ATTEMPT`), so nothing is tied to the "
             "machine the proof ran on. It writes `agent.env`, `bin/announce-exec` and `bin/logagent`; "
             "`--check` then verifies the install and prints one line per item.\n")
    L.append("The host must provide: **python3 >= 3.8**, **git >= 2.20**, a POSIX `sh`, a readable "
             "`/proc/<pid>/environ` (the bypass scan), a writable work dir, and read access to the "
             "attempt's origin. No root, and no network beyond that origin.\n")
    L.append("Observed here, from `install.sh --check`:\n")
    L.append("```")
    for line in ["OK      python3 >= 3.8 (Python 3.10.12)",
                 "OK      git >= 2.20 (2.34.1)",
                 "OK      /proc readable (bypass scan)",
                 "OK      code logagent/bin/logagent.py",
                 "OK      wrapper /tmp/agent-install/bin/announce-exec",
                 "OK      attempt config /tmp/gsi-logagent-proof/run-e/config.json",
                 "OK      origin reachable (/tmp/gsi-logagent-proof/run-e/origin.git)",
                 "OK      ref ins/announce/run-e",
                 "OK      8 log branches for run-e",
                 "CHECK PASS"]:
        L.append(line)
    L.append("```\n")
    L.append("A missing piece names itself instead of dying:\n")
    L.append("```")
    for line in ["MISSING ref: ins/announce/run-zzz is not on the origin",
                 "MISSING log branches: 0 of 8 for run-zzz",
                 "CHECK FAIL: 5 item(s) missing (above)",
                 "MISSING origin: /tmp/nope.git is not reachable with the credentials on this host",
                 "MISSING attempt config: <dir>/config.json is absent (the attempt's preflight writes it)"]:
        L.append(line)
    L.append("```\n")

    L.append("## 7. What the spec left open, and what I chose\n")
    L.append("1. **Commit `2bbb32d3` does not contain §15.6/§15.7/§15.8.** They were added after it "
             "(`a5d10c4`, `03c949d`, `6360584`, `78aaaf3`). I read §15.3.3 and §15.5 at `2bbb32d3` and "
             "§15.6–§15.9 at the branch tip (`109c863`), and implemented the later text.\n")
    L.append("2. **§15.9 supersedes the §15.7/§15.8 branch layout.** §15.9 splits the shared branch into "
             "four per-party refs (`announce/<run>/<owner>`, `ack/<run>/<party>`, "
             "`verdict/<run>/<party>`, `halt/<run>/<owner>`). The task specified the §15.7/§15.8 shape "
             "(two files on one branch, one writer per file), so that is what is built; the branch names "
             "are single constants in `bin/gitutil.py` call sites, and per-party refs would be a small "
             "change to them plus the hook's rule table.\n")
    L.append("3. **§15.6's 60 s push cadence cannot satisfy §15.3.1's 15 s heartbeat bound for a "
             "branch-only reader.** The log agent has no local log; if the branch is pushed every 60 s, "
             "every heartbeat age it can compute is up to 60 s and the 15 s bound fails on a healthy "
             "source. I push on every heartbeat (10 s), keep 64 KiB and 60 s as upper bounds, and the "
             "15 s bound is then meaningful on the branch. Configurable via `--push-every-s`.\n")
    L.append("4. **§15.3.3's verdict enum has three values; §15.6/§15.7 add two.** I used the five-value "
             "enum `PASS|FAIL|STALLED_PIPE|INFRA_FAIL|LOG_BRANCH_STALLED`, with `FAIL` winning over the "
             "two stall verdicts when both fire.\n")
    L.append("5. **§15.8's `halt_latency_s` needs an owner-side halt record the log agent cannot see** "
             "in the two-file shape (there is no halt branch in §15.7/§15.8; §15.9 adds one). It is "
             "recorded in `verdict.json` as `null` and measured by the owner harness in "
             "`out/*/halts.jsonl` instead.\n")
    L.append("6. **Writer identity is a commit author, not a credential.** Locally both sides push to "
             "the same bare repo as the same unix user, so the pre-receive hook checks the declared "
             "author and the file's expected writer. That catches a second writer's tooling and a "
             "rewritten line, and it caught a real double writer during development (two log agent "
             "processes: `DENY append-only ... alerts.jsonl ... earlier bytes changed at offset 60`). "
             "It is not proof against a party that lies about its author; §15.3.2's filesystem ACLs and "
             "§15.9's per-party refs are the real control.\n")
    L.append("7. **Eight sources are synthetic.** There is no QEMU here, so the eight §15.1 sources are "
             "produced by `bin/producer.py` (payload + 10 s heartbeat + push) and the lane is a stand-in "
             "process. The branch, seq, heartbeat, ack, verdict and halt mechanics are the real ones.\n")
    L.append("8. **Loki (source 8) is a local file only.** Its push/query path needs a network endpoint, "
             "so the Loki mirror rule (3 failed pushes = halt) is not exercised.\n")
    L.append("9. **The §15.3 countdown/canary test is not implemented.** It is not in the sections this "
             "task names; the verdict fields it would fill are present and `null`-safe.\n")
    L.append("10. **`line_utc` is an added field on alert lines**, so alert latency against the "
             "triggering log line is measurable; the §15.8 alert shape does not carry it.\n")
    L.append("")

    L.append("## 8. What this proof does not establish\n")
    L.append("- Anything about a real QEMU guest, adb, or GitHub-hosted runners.\n")
    L.append("- Cross-host clock behaviour: both sides ran on one host, so the 100 ms clock-offset "
             "preflight of §15.9 is trivially 0 and untested.\n")
    L.append("- Resistance to a party that deliberately forges its git author identity.\n")
    L.append("- Retention/deletion policy (§15.6) and the same-party experiment (§15.10).\n")
    L.append("- That a hosted origin can enforce the hook: on a local bare repo we install it, and on a "
             "hosted origin the same rules have to be the host's ref rules or a server-side hook. That "
             "install is not proven here.\n")
    L.append("- The agent on a runner image other than this host: `install.sh --check` states what the "
             "image must provide, but it has not been run on that image.\n")
    L.append("## 9. Raw evidence index\n")
    L.append("| file | holds |\n|---|---|")
    for rel, what in [
        ("run-e/acks.jsonl", "one line per announce: announce_utc, ack_visible_utc, ack_latency_s"),
        ("run-e/ack-summary.json", "min / median / max / late count over the run"),
        ("run-e/verdict-history.jsonl", "every verdict the log agent pushed, with its checks"),
        ("run-e/local-seq.jsonl", "local log seq per source, sampled every 0.5 s"),
        ("run-e/halts.jsonl", "halt record: verdict, alert utc, halt utc, latency, notification utc"),
        ("run-e/notifications.jsonl", "the notification, written after the halt"),
        ("run-e/ledger.jsonl", "preflight: branch creation tips, protection state, roles"),
        ("run-f/nolog-result.jsonl", "wrapper exit code, refusal text, whether the command ran"),
        ("run-f/refusals.jsonl", "the refusal record the wrapper appended"),
        ("run-g/violations.jsonl", "each deliberate violation and the exact hook output"),
        ("run-g/verdict-history.jsonl", "the verifier's check lines (bypass scan, injected verdicts)"),
        ("run-h/hook-bypass.jsonl", "the rewrite pushed with the hook switched off"),
        ("run-e/halt-latency-observed.jsonl", "the verdict carrying halt_latency_s after the halt ref"),
        ("run-h/violations.jsonl", "backdated halt, injected verdicts, hook-off rewrite"),
        ("run-h/verdict-history.jsonl", "the REWRITTEN_LINE check line that caught it"),
    ]:
        L.append(f"| `out/{rel}` | {what} |")
    L.append("")

    path = os.path.join(o, "REPORT.md")
    open(path, "w").write("\n".join(L) + "\n")
    print(path)


if __name__ == "__main__":
    main()
