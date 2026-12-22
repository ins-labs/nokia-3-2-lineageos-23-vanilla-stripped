#!/usr/bin/env python3
"""Build a synthetic lane's log artefacts, for CHK-LOGTEST and for a human reading a failure.

    checks/fixtures/mk_logtest_lane.py --out /tmp/lane --scenario clean
    checks/fixtures/mk_logtest_lane.py --out /tmp/lane --scenario dead
    checks/fixtures/mk_logtest_lane.py --out /tmp/lane --list

It writes the shape section 15.3 says a lane leaves behind:

    <out>/logs/run-1/<source>.log         eight of them, seq/off/ts/mono/src lines (section 15.2)
    <out>/logs/run-1/challenge-<n>.json   one per countdown cycle, with a nonce per source
    <out>/replies/run-1/reply-<n>.json    the log agent's last five lines per source

Every scenario is the same lane with one thing broken, so a check that passes one and fails
another is deciding the thing that changed. Nothing here is a substitute for a real lane: the
timeline is synthetic, monotonic seconds starting at 100.0, 130 s long, with a line every 5 s per
source. It exists so a check can be seen to fail on purpose (the plan's made-to-fail proof) and so
`check_logtest.py --run-dir` can be exercised without a QEMU boot.
"""
import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path

SOURCES = ("serial-hvc1", "logcat", "dmesg", "tombstone-anr",
           "qemu", "actions", "heartbeat", "loki")
GUEST = ("logcat", "dmesg")
RUN = "run-1"
T0 = 100.0          # first mono value
SPAN = 130.0        # the attempt's last mono, relative to T0
STEP = 5.0
PAYLOAD = {
    "serial-hvc1": "Booting Linux on physical CPU 0x0",
    "logcat": "I/ActivityManager: Start proc com.android.settings",
    "dmesg": "[  120.3301] binder: transaction ok",
    "tombstone-anr": "watcher: /data/anr unchanged",
    "qemu": "qemu: qmp query-status running",
    "actions": "step: boot-test completed rc=0",
    "heartbeat": "STATE.json phase=boot",
    "loki": "loki: push ok",
}

SCENARIOS = {
    # name: (cycles, zeros[, span]) - span defaults to SPAN; a scenario that needs a cycle past
    # 600 s has to run longer than the default attempt, or the gap it plants cannot exist.
    "clean":     (3, [1.0, 62.0, 124.0]),
    "missing":   (3, [1.0, 62.0, 124.0]),
    "dead":      (2, [1.0, 62.0]),
    "stalled":   (3, [1.0, 62.0, 124.0]),
    "gap":       (3, [1.0, 62.0, 124.0]),
    "prefix":    (3, [1.0, 62.0, 124.0]),
    "canary":    (3, [1.0, 62.0, 124.0]),
    "noreply":   (3, [1.0, 62.0, 124.0]),
    "nocycle":   (0, []),
    "slow":      (3, [1.0, 30.0, 124.0]),
    "cyclestale": (2, [1.0, 124.0]),
    # B5's upper bound: cycle 3 starts 638 s after cycle 2, past the 600 s ceiling. Needs a
    # longer attempt, which is why a scenario may carry its own span.
    "overrun":   (3, [1.0, 62.0, 700.0], 760.0),
}


def nonce_for(cycle):
    """16 hex characters, distinct per cycle, and not a substring of another cycle's."""
    return f"{cycle:02d}" + "0123456789abcd"


def timeline(src, span=SPAN):
    """(relative time, text) records for one source, before any scenario is applied."""
    recs = [(0.0, "HEARTBEAT preflight capture_pid=0 payload_seq=0"),
            (0.5, "START capture-ready"),
            (1.0, PAYLOAD[src]),
            (1.5, PAYLOAD[src]),
            (2.0, PAYLOAD[src])]
    t, i = 6.0, 3
    while t < span:
        if i % 3 == 0:
            recs.append((t, f"HEARTBEAT capture-alive payload_seq={i}"))
        else:
            recs.append((t, PAYLOAD[src]))
        t += STEP
        i += 1
    recs.append((span, "STOP capture-exit payload_seq=0"))
    return recs


def build(out, scenario):
    if scenario not in SCENARIOS:
        raise SystemExit(f"unknown scenario {scenario!r}; want one of {', '.join(SCENARIOS)}")
    entry = SCENARIOS[scenario]
    cycles, zeros = entry[0], entry[1]
    span = entry[2] if len(entry) > 2 else SPAN
    logs = out / "logs" / RUN
    replies = out / "replies" / RUN
    if out.exists():
        shutil.rmtree(out)
    logs.mkdir(parents=True)
    replies.mkdir(parents=True)

    recs = {src: timeline(src, span) for src in SOURCES}

    # --- the one planted defect that changes the stream itself -------------------------
    if scenario == "dead":                      # qemu stops writing at t=70, attempt runs to 130
        recs["qemu"] = [r for r in recs["qemu"] if r[0] <= 70.0]
    if scenario == "stalled":                   # dmesg freezes from t=60 until the last line
        recs["dmesg"] = [r for r in recs["dmesg"] if r[0] <= 60.0 or r[0] >= SPAN]
    if scenario == "cyclestale":                # loki silent 20 -> 130; cycle 2 starts at 124
        recs["loki"] = [r for r in recs["loki"] if r[0] <= 20.0 or r[0] >= SPAN]

    # --- canaries: in-band for host sources, sidecar for the two guest sources ---------
    canaries = {}
    for cycle, zero in enumerate(zeros, 1):
        canaries[cycle] = {}
        for src in SOURCES:
            nonce = nonce_for(cycle)
            if src in GUEST:
                canaries[cycle][src] = {"nonce": nonce, "mode": "sidecar", "write_mono": zero}
            else:
                canaries[cycle][src] = {"nonce": nonce, "mode": "inband", "write_mono": zero}
                if scenario == "canary" and cycle == 2 and src == "qemu":
                    continue                    # planted: the nonce never reaches qemu's stream
                if max(t for t, _ in recs[src]) < zero + 0.5:
                    continue                    # a dead source cannot take a canary either
                recs[src].append((zero + 0.5, f"CANARY {nonce}"))

    # --- sequence numbers, then the one planted defect that changes the numbering ------
    numbered = {}
    for src in SOURCES:
        ordered = sorted(recs[src], key=lambda r: r[0])
        numbered[src] = [(i + 1, t, text) for i, (t, text) in enumerate(ordered)]
    if scenario == "gap":                       # serial-hvc1 loses one line in transit
        dropped = 0
        kept = []
        for seq, t, text in numbered["serial-hvc1"]:
            if dropped == 0 and abs(t - 56.0) < 0.01:
                dropped = 1
                continue
            kept.append((seq, t, text))
        numbered["serial-hvc1"] = kept

    # --- bytes: off is the offset of the record, recomputed after every drop -----------
    written = {}
    for src in SOURCES:
        data, off, rows = b"", 0, []
        for seq, t, text in numbered[src]:
            mono = T0 + t
            line = (f"seq={seq} off={off} ts=2026-12-22T05:58:0{int(t) % 10}.000Z "
                    f"mono={mono:.3f} src={src} {text}\n")
            raw = line.encode()
            rows.append({"seq": seq, "t": t, "start": off, "end": off + len(raw), "raw": raw})
            data += raw
            off += len(raw)
        written[src] = {"data": data, "rows": rows}
        (logs / f"{src}.log").write_bytes(data)
    if scenario == "missing":                   # logcat never created its file
        (logs / "logcat.log").unlink()

    # --- challenges and replies --------------------------------------------------------
    for cycle, zero in enumerate(zeros, 1):
        chal = {"cycle": cycle, "zero_mono": T0 + zero, "canaries": {}}
        reply = {"sources": {}}
        for src in SOURCES:
            c = dict(canaries[cycle][src])
            rows = written[src]["rows"]
            at_zero = [r for r in rows if r["t"] <= zero]
            c["sidecar_seq"] = at_zero[-1]["seq"] if at_zero else 0
            c["sidecar_off"] = at_zero[-1]["end"] if at_zero else 0
            c["sidecar_sha256"] = (hashlib.sha256(at_zero[-1]["raw"]).hexdigest()
                                   if at_zero else "")
            chal["canaries"][src] = c
            seen = [r for r in rows if r["t"] <= zero + 1.25]
            if not seen:
                continue
            reply["sources"][src] = {
                "seq": seen[-1]["seq"],
                "off": seen[-1]["end"],
                "lines": [r["raw"].decode().rstrip("\n") for r in seen[-5:]],
                "canary_seen": True,
            }
        (logs / f"challenge-{cycle}.json").write_text(json.dumps(chal, indent=2, sort_keys=True))
        if scenario == "prefix" and cycle == 2:  # the log agent's line does not match the log
            reply["sources"]["logcat"]["lines"][2] += " (edited after the fact)"
        if scenario == "noreply" and cycle == 2:
            continue
        (replies / f"reply-{cycle}.json").write_text(json.dumps(reply, indent=2, sort_keys=True))
    return logs, replies


def main(argv):
    ap = argparse.ArgumentParser(add_help=True)
    ap.add_argument("--out", required=False, help="directory to write the lane into")
    ap.add_argument("--scenario", default="clean")
    ap.add_argument("--list", action="store_true", help="print the scenarios and exit")
    a = ap.parse_args(argv)
    if a.list:
        for name in SCENARIOS:
            print(name)
        return 0
    if not a.out:
        print("mk_logtest_lane: --out is required", file=sys.stderr)
        return 2
    logs, replies = build(Path(a.out).resolve(), a.scenario)
    print(f"{a.scenario}: logs={logs} replies={replies}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
