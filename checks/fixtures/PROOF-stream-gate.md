# PROOF: CHK-STREAM-GATE

C7 is "NO_LOG gate: any source heartbeat >15 s/missing -> wrapper refuses, command not executed"; B11 is "STALLED_PIPE byte-counter watchdog every 5 s; heartbeat-only advancement = FAIL". The lane's gate is `scripts/stream-gate.sh`, and it writes what it saw into `stream-gate.log` and `stream-gate.state`; the check decides both rows from those two records and the pass's `phase-clocks.tsv`. Each case below is a lane directory with one thing broken, built by `checks/fixtures/stream-gate/make_lane.py`, with the lines copied from the gate's own formats.

Run on 2026-12-22 with `bash checks/fixtures/proof_stream_gate.sh` on this tree; the output is the check's own, pasted whole.

```
--- pass-control
    gate:     /tmp/tmp.uNSAkED2c0/pass-control/stream-gate.log: 3 decision(s), 2 host=live, 0 refusal(s)
    NOTE CHK-STREAM-GATE the gate's 5 s loop is inside one invocation and is not logged: what is decided here is that the counters advanced between gate decisions, not the interval of the loop that watched them
    PASS CHK-STREAM-GATE the gate ran, refused with a reason, kept one story and stopped the pass; its counters advanced, at /tmp/tmp.uNSAkED2c0/pass-control
    PROOF OK: exit 0 -
--- pass-refused
    gate:     /tmp/tmp.uNSAkED2c0/pass-refused/stream-gate.log: 3 decision(s), 1 host=live, 1 refusal(s)
    refused:  first at 2026-12-22T06:05:00Z (host): reason="serial.log has not grown in 30s and not since the previous gate check (prev=1024B now=1024B)
    NOTE CHK-STREAM-GATE the gate's 5 s loop is inside one invocation and is not logged: what is decided here is that the counters advanced between gate decisions, not the interval of the loop that watched them
    PASS CHK-STREAM-GATE the gate ran, refused with a reason, kept one story and stopped the pass; its counters advanced, at /tmp/tmp.uNSAkED2c0/pass-refused
    PROOF OK: exit 0 -
--- no-host-line
    gate:     /tmp/tmp.uNSAkED2c0/no-host-line/stream-gate.log: 1 decision(s), 0 host=live, 0 refusal(s)
    NOTE CHK-STREAM-GATE no host=live line: the gate never passed the host stream, so there is no counter pair to compare and B11 is decided by the C7 findings
    NOTE CHK-STREAM-GATE the gate's 5 s loop is inside one invocation and is not logged: what is decided here is that the counters advanced between gate decisions, not the interval of the loop that watched them
    FATAL CHK-STREAM-GATE GATE-NOT-RUN stream-gate.log holds no `host=` line: C7's gate is the wrapper that refuses when a stream is dead, and a lane whose record shows no gate decision has not shown that the gate ran at all
    CHK-STREAM-GATE: the no-log gate's record does not hold (GATE-NOT-RUN)
    PROOF OK: exit 1 GATE-NOT-RUN
--- no-guest-line
    gate:     /tmp/tmp.uNSAkED2c0/no-guest-line/stream-gate.log: 1 decision(s), 1 host=live, 0 refusal(s)
    NOTE CHK-STREAM-GATE the gate's 5 s loop is inside one invocation and is not logged: what is decided here is that the counters advanced between gate decisions, not the interval of the loop that watched them
    FATAL CHK-STREAM-GATE GATE-NOT-RUN stream-gate.log holds no `guest=` line: the guest's logcat stream was never gated, and the rule names every source
    CHK-STREAM-GATE: the no-log gate's record does not hold (GATE-NOT-RUN)
    PROOF OK: exit 1 GATE-NOT-RUN
--- refusal-unexplained
    gate:     /tmp/tmp.uNSAkED2c0/refusal-unexplained/stream-gate.log: 3 decision(s), 1 host=live, 1 refusal(s)
    refused:  first at 2026-12-22T06:05:00Z (host): reason=""
    NOTE CHK-STREAM-GATE the gate's 5 s loop is inside one invocation and is not logged: what is decided here is that the counters advanced between gate decisions, not the interval of the loop that watched them
    FATAL CHK-STREAM-GATE GATE-REFUSAL-UNEXPLAINED stream-gate.log:2 records host=dead with no reason="...": a refusal that does not say which stream was dead and why cannot be told from a gate that failed for its own reasons
    CHK-STREAM-GATE: the no-log gate's record does not hold (GATE-REFUSAL-UNEXPLAINED)
    PROOF OK: exit 1 GATE-REFUSAL-UNEXPLAINED
--- state-conflict
    gate:     /tmp/tmp.uNSAkED2c0/state-conflict/stream-gate.log: 3 decision(s), 2 host=live, 0 refusal(s)
    NOTE CHK-STREAM-GATE the gate's 5 s loop is inside one invocation and is not logged: what is decided here is that the counters advanced between gate decisions, not the interval of the loop that watched them
    FATAL CHK-STREAM-GATE GATE-STATE-CONFLICT stream-gate.log's last host verdict is 'live' and stream-gate.state says host='dead': two records of one gate that disagree mean one of them is not the gate's
    CHK-STREAM-GATE: the no-log gate's record does not hold (GATE-STATE-CONFLICT)
    PROOF OK: exit 1 GATE-STATE-CONFLICT
--- state-missing
    gate:     /tmp/tmp.uNSAkED2c0/state-missing/stream-gate.log: 2 decision(s), 1 host=live, 0 refusal(s)
    NOTE CHK-STREAM-GATE the gate's 5 s loop is inside one invocation and is not logged: what is decided here is that the counters advanced between gate decisions, not the interval of the loop that watched them
    FATAL CHK-STREAM-GATE GATE-STATE-MISSING stream-gate.state is missing: the gate's second record is what a reader checks the log against, and one record alone cannot disagree with itself
    CHK-STREAM-GATE: the no-log gate's record does not hold (GATE-STATE-MISSING)
    PROOF OK: exit 1 GATE-STATE-MISSING
--- ran-after-refusal
    gate:     /tmp/tmp.uNSAkED2c0/ran-after-refusal/stream-gate.log: 3 decision(s), 1 host=live, 1 refusal(s)
    refused:  first at 2026-12-22T06:05:00Z (host): reason="serial.log has not grown in 30s"
    NOTE CHK-STREAM-GATE the gate's 5 s loop is inside one invocation and is not logged: what is decided here is that the counters advanced between gate decisions, not the interval of the loop that watched them
    FATAL CHK-STREAM-GATE GATE-RAN-AFTER-REFUSAL the gate refused at 2026-12-22T06:05:00Z (stream-gate.log:2) and phase-clocks.tsv:4 records settle-end at 2026-12-22T06:30:00Z: C7's refusal is the end of the attempt, so nothing may be recorded after it
    CHK-STREAM-GATE: the no-log gate's record does not hold (GATE-RAN-AFTER-REFUSAL)
    PROOF OK: exit 1 GATE-RAN-AFTER-REFUSAL
--- no-counter
    gate:     /tmp/tmp.uNSAkED2c0/no-counter/stream-gate.log: 3 decision(s), 2 host=live, 0 refusal(s)
    NOTE CHK-STREAM-GATE the gate's 5 s loop is inside one invocation and is not logged: what is decided here is that the counters advanced between gate decisions, not the interval of the loop that watched them
    FATAL CHK-STREAM-GATE STALLED-NO-COUNTER stream-gate.log:2 is a host=live line without the hvc byte counter: B11's watchdog is a byte counter, and a line without one cannot show that anything advanced
    CHK-STREAM-GATE: the no-log gate's record does not hold (STALLED-NO-COUNTER)
    PROOF OK: exit 1 STALLED-NO-COUNTER
--- stalled
    gate:     /tmp/tmp.uNSAkED2c0/stalled/stream-gate.log: 3 decision(s), 2 host=live, 0 refusal(s)
    NOTE CHK-STREAM-GATE the gate's 5 s loop is inside one invocation and is not logged: what is decided here is that the counters advanced between gate decisions, not the interval of the loop that watched them
    FATAL CHK-STREAM-GATE STALLED-PIPE stream-gate.log:2 reports serial.log at 1024 bytes, and the gate line before it reported 1024: the console record did not advance between two gate checks. Growth in the side logs only is a heartbeat, not a stream
    CHK-STREAM-GATE: the no-log gate's record does not hold (STALLED-PIPE)
    PROOF OK: exit 1 STALLED-PIPE
--- counter-conflict
    gate:     /tmp/tmp.uNSAkED2c0/counter-conflict/stream-gate.log: 3 decision(s), 2 host=live, 0 refusal(s)
    NOTE CHK-STREAM-GATE the gate's 5 s loop is inside one invocation and is not logged: what is decided here is that the counters advanced between gate decisions, not the interval of the loop that watched them
    FATAL CHK-STREAM-GATE STALLED-COUNTER-CONFLICT stream-gate.log:2 says the console grew from 1600 bytes and reports 1500: a record that claims growth from a number at or above its own cannot be read
    CHK-STREAM-GATE: the no-log gate's record does not hold (STALLED-COUNTER-CONFLICT)
    PROOF OK: exit 1 STALLED-COUNTER-CONFLICT
--- clock-backwards
    gate:     /tmp/tmp.uNSAkED2c0/clock-backwards/stream-gate.log: 3 decision(s), 2 host=live, 0 refusal(s)
    NOTE CHK-STREAM-GATE the gate's 5 s loop is inside one invocation and is not logged: what is decided here is that the counters advanced between gate decisions, not the interval of the loop that watched them
    FATAL CHK-STREAM-GATE STALLED-CLOCK-BACKWARDS stream-gate.log:2 is stamped 2026-12-22T06:00:00Z and the line before it 2026-12-22T06:05:00Z: the gate's own stamps do not move forward, so no interval between them can be read
    CHK-STREAM-GATE: the no-log gate's record does not hold (STALLED-CLOCK-BACKWARDS)
    PROOF OK: exit 1 STALLED-CLOCK-BACKWARDS
--- unparseable-line
    gate:     /tmp/tmp.uNSAkED2c0/unparseable-line/stream-gate.log: 2 decision(s), 1 host=live, 0 refusal(s)
    NOTE CHK-STREAM-GATE the gate's 5 s loop is inside one invocation and is not logged: what is decided here is that the counters advanced between gate decisions, not the interval of the loop that watched them
    FATAL CHK-STREAM-GATE GATE-LINE-UNPARSEABLE stream-gate.log:1 has no `<UTC> ` prefix: 'HARNESS-STREAM-GATE host=live ok serial.log=1024B(+1024) qemu-host.log=64B hvc-console.log=48B qemu_'; every line the gate writes starts with its stamp
    CHK-STREAM-GATE: the no-log gate's record does not hold (GATE-LINE-UNPARSEABLE)
    PROOF OK: exit 1 GATE-LINE-UNPARSEABLE
--- missing-record
    FATAL CHK-STREAM-GATE GATE-EVIDENCE-MISSING /tmp/tmp.uNSAkED2c0/missing-record/stream-gate.log is missing: C7 and B11 are decided from the gate's own record
    PROOF OK: exit 2 GATE-EVIDENCE-MISSING

14/14 cases behaved
```
