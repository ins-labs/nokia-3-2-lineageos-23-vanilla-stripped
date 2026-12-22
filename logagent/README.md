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
| `logs/<run>/<source>` (8) | `<source>.log` | the attempt owner |
| `<owner>/announce/<run>` | `announce.jsonl` | the attempt owner's wrapper |
| `<log-agent>/ack/<run>` | `ack.jsonl` | the log agent |
| `<log-agent>/verdict/<run>` | `alerts.jsonl`, `verdict.json` | the log agent |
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
| `bin/logagent.py` | 2 s poll of the announce branch, on-branch acks, immediate alerts, per-cycle verifier, verdict push |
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
