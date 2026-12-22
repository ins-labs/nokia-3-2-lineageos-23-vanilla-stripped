# Log agent — attempt logging over git branches

Implements the log-agent half of `09-detailed-extraction.md` §15.6 (one branch
per log source per attempt), §15.7 (announce branch, direct actor↔log-agent
channel), §15.8 (verdict branch, mechanical halt) and §15.3.3 (verdict fields,
byte/seq watchdog, STALLED_PIPE). Also §15.5 rule 2 (NO_LOG gate before an
announce) and rule 6 (bypass scan).

Local only. `preflight.py` creates a bare repo that stands in for the attempt's
origin; nothing here reaches the network, a credential or a real QEMU.

## Install on a host

```
./install.sh --repo <url> --party <name> --work <dir> [--run <run-id>] [--origin <url>]
./install.sh --check --work <dir>
```

Needs python3 >= 3.8 and git >= 2.20, nothing else: no root, no docker, no pip,
no network beyond the repo. `--check` prints one line per item and names the
missing thing.

## Run the proof

```
sh logagent/run-proof.sh
```

It creates `/tmp/gsi-logagent-proof/<run>/origin.git` per scenario, runs the
four scenarios, and writes `logagent/out/REPORT.md` with every measured number.
`WORK=` and `OUT=` override the paths; `SCENARIOS=run-b FRESH=0 sh run-proof.sh`
re-runs one stage against an existing work dir.

## Shape of a run

| ref | files | sole writer |
|---|---|---|
| `logs/<run>/<source>` (8) | `<source>.log` | the attempt owner's forwarder (`qemu.log` included: QEMU's own `-D` trace lives in `in/qemu.raw.log`) |
| `logs/<run>` (not a ref) | `challenge-<n>.json` | the verifier |
| `replies/<run>` (not a ref) | `reply-<n>.json` | the log agent |
| `<owner>/announce/<run>` | `announce.jsonl` | the attempt owner's wrapper |
| `<log-agent>/ack/<run>` | `ack.jsonl` | the log agent |
| `<log-agent>/verdict/<run>` | `alerts.jsonl` | the log agent |
| `<log-agent>/verdict/<run>` | `verdict.json` | the verifier |
| `<owner>/halt/<run>` | `halt.jsonl` | the attempt owner's harness |

`bin/hooks/pre-receive` is the protection: fast-forward only on every managed
ref, the exact file set per branch, the declared writer per file, and
append-only for every log, `announce.jsonl`, `ack.jsonl` and `alerts.jsonl`.
Each refusal prints one `DENY ...` line naming the rule.

## Components

| file | role |
|---|---|
| `bin/preflight.py` | bare origin, hook, 8 orphan log branches with a preflight heartbeat, announce and verdict branches, ledger, config |
| `bin/producer.py` | one source: `seq/off/ts/mono` lines, fsync, 10 s heartbeat, push on heartbeat / 64 KiB / 60 s |
| `bin/announce_exec.py` | NO_LOG gate → append announce → push → only then execute |
| `bin/logagent.py` | 2 s poll of the announce branch, on-branch acks, immediate alerts, and the §15.3 reply to every challenge |
| `bin/verifier.py` | the §15.3 countdown: challenge, nonce canaries, reply validation, `verdict.json` |
| `bin/ackmeas.py` | independent ack-latency measurer (never trusts the log agent's own clock) |
| `bin/harness.py` | owner side: lane, announces, 2 s verdict poll, halt before notification |
| `bin/lane.py` | stand-in for the QEMU lane, in its own session so `killpg` is the halt |
| `bin/gitutil.py` | ls-remote / fetch / replay-onto-tip commit and push |

## Decisions and open points

`REPORT.md` §6 lists what the spec left ambiguous and what was chosen. The two
that change behaviour most: the §15.6 60 s push cadence is lowered to one push
per heartbeat so a branch-only reader can apply the 15 s heartbeat bound, and
the branch layout follows §15.7/§15.8 (shared branch, one writer per file)
rather than the later §15.9 per-party refs.

## The countdown (§15.3), and who writes what

`bin/verifier.py` is the LLM-free countdown verifier and `bin/logagent.py` is
the reader that answers it. They are separate processes on the grading party's
host, with separate writable dirs: the verifier writes `challenge-<n>.json` and
`verdict.json`, the log agent writes `reply-<n>.json` and `alerts.jsonl`. The
reader never grades itself, and one file still has one writer.

- A cycle opens at 1 s, then exactly `interval` after the previous zero, with
  `interval` drawn from `[cycle_min, cycle_max]` = 60-600 s (B5). The next zero
  is scheduled from the previous zero, so a body that runs long is a named
  `CYCLE-OVERRUN`, not a drift.
- `zero_mono` is in the challenge file, so the owner's harness reads the
  countdown rather than being told about it.
- Each source gets a fresh nonce per cycle: host sources in band (the verifier
  appends `CANARY <nonce>` to `in/<source>.canary`, the forwarder turns it into
  a normal `seq/off` line), guest `logcat`/`dmesg` by sidecar `(seq, off,
  sha256)`. The reply must carry the nonce inside the prefix it reports, or be
  at or past the sidecar, or it did not come from a live read.
- `off` in a reply is the byte offset of its last reported line — the plan's
  prose, which Moos ruled normative on 2026-12-22. Its sample verifier slices
  `data[:off]`, i.e. treats it as the line's end; that code is the part that is
  wrong.
- The reply also carries the challenge's `epoch`; a reply answering a different
  epoch is `EPOCH-STALE`. That is the verifier's own bound, not the check's.
- The log agent's scan cycle (`cycle_s`, 12 s) is not the countdown: it is the
  in-cycle bound of §15.3.1 (heartbeat age ≤15 s), which a 60 s countdown
  cannot measure.

## In a real lane (`logagent: on` in `.github/workflows/harness.yml`)

The lane runs the owner side only. It never runs the verifier, never writes
`moos/ack` or `moos/verdict`, and holds no credential for the other party
(Moos, 2026-12-22, shape (c): the grader is the other party's, on its own
schedule).

| step | what happens | record line |
|---|---|---|
| 1 | `scripts/harness-vendor/logagent-lane.sh` starts the supervisor | `LANE-START` |
| 2 | preflight: `ins/announce`, `ins/halt`, `ins/halt-ready` and the eight `logs/<run>/<src>` branches, then one forwarder per source tailing the lane's own capture file | `FORWARDER ...` |
| 3 | the guest console loop routes logcat, dmesg and tombstone-anr off the console (this image has no adbd), and refuses to be ready until a real guest line has reached each feed | `GUEST-FEED transport=console-loop ...`, `GUEST-FEED-READY`, or `GUEST-FEED-ABSENT` |
| 4 | all eight branches present | `READY branches=8` |
| 5 | the handover: `ins/halt-ready/<run>` pushed with the run id, the eight branch names and a timestamp | `HANDOVER ... push=ok tip=...`, or `LANE-STOP reason="the handover push failed"` |
| 6 | the halt path: `moos/verdict/<run>` is read-only, unauthenticated. FAIL / STALLED_PIPE / LOG_BRANCH_STALLED prints the alert, kills the lane's process group, exits 5. No verdict by `--handover-wait` is `HANDOVER-PENDING`, exit 0 | `VERDICT`, `ALERT`, `KILL`, `LANE-FAIL`, `HANDOVER-PENDING`, `LANE-END` |

The lane never concludes PASS. `LANE-END ... last=PASS` means the grader said
so, and says `note="reported, not concluded"` in the same line. The lane's own
CHK-LOGTEST step runs `--logs-only`: the countdown artefacts belong to the
grader, so the step decides the eight sources and says the cycles are not
decided there.

Proof: `sh fixtures/proof_lane.sh {unconfigured|guest-absent|handover-failed|pending|fail|clean}`.
