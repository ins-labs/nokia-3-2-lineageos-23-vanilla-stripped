# GSI log agent — local proof

Base commit: `2bbb32d3` (gsi-boot-review). Implemented sections: §15.6 log branches, §15.7 announce branch, §15.8 verdict branch, §15.3.3 verdict/watchdog fields, §15.5 rule 2 NO_LOG gate and rule 6 bypass scan.

Everything below ran against a bare repo created by `preflight.py` on this host. No network, no credentials, no GitHub write, no browser.

Run it with one command:

```
sh logagent/run-proof.sh
```

## 1. Ack latency

Measured by `bin/ackmeas.py`, which is not the log agent: it polls `announce/<run>` every 0.2 s and stamps the wall-clock instant an ack line first becomes visible in a fetched tree. Latency = `ack_visible_utc - announce_utc`; the log agent's own `ack_utc` is recorded in `acks.jsonl` and never used for the number.

| n | min (s) | median (s) | max (s) | p95 (s) | over 5 s |
|---|---|---|---|---|---|
| 21 | 0.355 | 1.487 | 2.512 | 2.386 | 0 |

First three rows of `out/run-a/acks.jsonl`:

```
{"ack_latency_s": 2.31, "ack_tip": "12634951afdde662aabf5ec9167f557f384a3944", "ack_utc_self": "2026-12-22T04:09:04.441Z", "ack_visible_utc": "2026-12-22T04:09:04.586Z", "action_id": "A-0001", "announce_utc": "2026-12-22T04:09:02.276Z"}
{"ack_latency_s": 0.355, "ack_tip": "12634951afdde662aabf5ec9167f557f384a3944", "ack_utc_self": "2026-12-22T04:09:04.441Z", "ack_visible_utc": "2026-12-22T04:09:04.586Z", "action_id": "A-0002", "announce_utc": "2026-12-22T04:09:04.231Z"}
{"ack_latency_s": 0.551, "ack_tip": "de4d32a74598ef95b169fd382c80b830efaf6522", "ack_utc_self": "2026-12-22T04:09:06.557Z", "ack_visible_utc": "2026-12-22T04:09:06.681Z", "action_id": "A-0003", "announce_utc": "2026-12-22T04:09:06.130Z"}
```

## 2. Tip advancement per cycle, branch seq vs local seq

Per cycle from `out/run-a/verdict-history.jsonl` (the verdict the log agent pushed) and `out/run-a/local-seq.jsonl` (the owner side's local log seq sampled every 0.5 s). `lag = branch last_seq - local last_seq` at the verdict's own utc. A negative lag means the branch is behind the local log, which is the 10 s push cadence; a positive lag would mean the branch carries lines the local log does not have, which is forgery.

| cycle | verdict | branches advancing | max lag (lines) | branch seq / local seq (qemu) |
|---|---|---|---|---|
| 1 | PASS | 8/8 | -3 | 2 / 7 |
| 2 | PASS | 8/8 | -3 | 13 / 18 |
| 3 | PASS | 8/8 | -5 | 22 / 30 |
| 4 | PASS | 8/8 | 0 | 41 / 42 |
| 5 | PASS | 8/8 | 0 | 50 / 53 |
| 6 | FAIL | 7/8 | 0 | 60 / 64 |

All eight sources at cycle 5:

| source | branch tip | branch last_seq | local last_seq | lag (lines) | heartbeat age (s) |
|---|---|---|---|---|---|
| actions | d1f8680efa86 | 29 | 29 | 0 | 3.919 |
| dmesg | 6c312055a254 | 47 | 47 | 0 | 7.084 |
| heartbeat | 18baac0e1b70 | 57 | 61 | -4 | 3.919 |
| logcat | 6303eb3f9820 | 50 | 53 | -3 | 3.894 |
| loki | d2bef8815924 | 49 | 52 | -3 | 3.833 |
| qemu | a656c595b3c5 | 50 | 53 | -3 | 3.894 |
| serial-hvc1 | 0d595141b40c | 50 | 53 | -3 | 3.975 |
| tombstone-anr | 8a283a0eb57f | 50 | 53 | -3 | 3.828 |

## 3. NO_LOG refusal (heartbeat stopped before the announce)

`run-b`: the `qemu` producer is stopped, the wrapper is asked to run an action 17 s later.

- wrapper exit code: `3`
- wrapper output: `NO_LOG qemu age=17.0s`
- command executed: `False` (marker file `A-NOLOG.mark` absent)
- announce lines before/after: `0` / `0` (nothing appended, so nothing to ack)
- refusal record: `{"action_id": "A-NOLOG", "announce_appended": false, "exact_command": "/bin/sh -c echo ran > /tmp/gsi-logagent-proof/run-b/executed/A-NOLOG.mark", "executed": false, "mono": 931.135, "refused": "NO_LOG", "sources": {"qemu": 17.01}, "utc": "2026-12-22T04:10:41.090Z"}`

## 4. FAIL halts with nobody in the path

`run-a`: after 21 announced actions, the `dmesg` capture is killed. The log agent's own cycle finds the dead heartbeat, pushes a halt alert, then the verdict; the owner harness sees it on its 2 s verdict poll and kills the lane before writing any notification.

- verdict: `FAIL`, alert utc `2026-12-22T04:10:07.079Z`, halt utc `2026-12-22T04:10:08.767Z`, **halt - alert = 1.688 s**
- lane killed: `True`, notification written after the halt: `2026-12-22T04:10:08.769Z` (chat in path: `False`)
- verdict tip: `bd05970b857fe897b2e372c045fe08333a090671`
- verdict checks at halt: `["FAIL CAPTURE_DEAD src=dmesg heartbeat_age_s=19.209", "FAIL LOG_BRANCH_STALLED src=dmesg tip=6c312055a254 unchanged two cycles"]`

## 5. Deliberate violations, one per check

### second-writer

- blocked: `True`
- exact output:

```
remote: DENY second-writer ref=refs/heads/announce/run-c file=announce.jsonl commit=e93f3103eefb author=logagent@verifier.local expected=owner@attempt.local reason="one writer per file (§15.6/§15.7/§15.8)"        
To /tmp/gsi-logagent-proof/run-c/origin.git
 ! [remote rejected] e93f3103eefbc19957684f7974944796953b1cc5 -> announce/run-c (pre-receive hook declined)
error: failed to push some refs to '/tmp/gsi-logagent-proof/run-c/origin.git'
```

### force-push

- blocked: `True`
- exact output:

```
remote: DENY non-fast-forward ref=refs/heads/logs/run-c/qemu old=740191e93923 new=b2b79dcd1add reason="force-push forbidden on logs/*: history is append-only (§15.6/§15.7)"        
To /tmp/gsi-logagent-proof/run-c/origin.git
 ! [remote rejected] b2b79dcd1add0ab75e02eeccae22b47125bb6ea4 -> logs/run-c/qemu (pre-receive hook declined)
error: failed to push some refs to '/tmp/gsi-logagent-proof/run-c/origin.git'
```

### rewritten-line

- blocked: `True`
- exact output:

```
remote: DENY append-only ref=refs/heads/logs/run-c/qemu file=qemu.log commit=7c870ee25fc7 detail="earlier bytes changed at offset 57" reason="history is append-only; a rewritten line is forged evidence (§15.6/§15.7)"        
To /tmp/gsi-logagent-proof/run-c/origin.git
 ! [remote rejected] 7c870ee25fc70af88fab85ce785bbaca03973152 -> logs/run-c/qemu (pre-receive hook declined)
error: failed to push some refs to '/tmp/gsi-logagent-proof/run-c/origin.git'
```

### unannounced-process

- halted: `True`, verdict `FAIL`, halt - alert = 1.91 s
- reason: `verdict FAIL`
- verifier check line: `FAIL bypass-scan UNANNOUNCED hits=73448:sh,73449:sleep`

### injected-verdict-STALLED_PIPE

- halted: `True`, verdict `STALLED_PIPE`, halt - alert = 1.824 s
- reason: `verdict STALLED_PIPE`
- log agent line: `INJECTED verdict=STALLED_PIPE (test-only, halts the owner's harness)`

### injected-verdict-LOG_BRANCH_STALLED

- halted: `True`, verdict `LOG_BRANCH_STALLED`, halt - alert = 1.608 s
- reason: `verdict LOG_BRANCH_STALLED`
- log agent line: `INJECTED verdict=LOG_BRANCH_STALLED (test-only, halts the owner's harness)`

### rewritten-line with the hook switched off (verifier catches it)

- pushed with the hook disabled: `True` (commit `cc73212b4b7ec379846d63ef7034fd2de259950f`)
- verifier check line: `FAIL REWRITTEN_LINE src=logcat line=1 offset=27`
- halt: verdict `FAIL`, halt - alert = 1.821 s

## 6. What the spec left open, and what I chose

1. **Commit `2bbb32d3` does not contain §15.6/§15.7/§15.8.** They were added after it (`a5d10c4`, `03c949d`, `6360584`, `78aaaf3`). I read §15.3.3 and §15.5 at `2bbb32d3` and §15.6–§15.9 at the branch tip (`109c863`), and implemented the later text.

2. **§15.9 supersedes the §15.7/§15.8 branch layout.** §15.9 splits the shared branch into four per-party refs (`announce/<run>/<owner>`, `ack/<run>/<party>`, `verdict/<run>/<party>`, `halt/<run>/<owner>`). The task specified the §15.7/§15.8 shape (two files on one branch, one writer per file), so that is what is built; the branch names are single constants in `bin/gitutil.py` call sites, and per-party refs would be a small change to them plus the hook's rule table.

3. **§15.6's 60 s push cadence cannot satisfy §15.3.1's 15 s heartbeat bound for a branch-only reader.** The log agent has no local log; if the branch is pushed every 60 s, every heartbeat age it can compute is up to 60 s and the 15 s bound fails on a healthy source. I push on every heartbeat (10 s), keep 64 KiB and 60 s as upper bounds, and the 15 s bound is then meaningful on the branch. Configurable via `--push-every-s`.

4. **§15.3.3's verdict enum has three values; §15.6/§15.7 add two.** I used the five-value enum `PASS|FAIL|STALLED_PIPE|INFRA_FAIL|LOG_BRANCH_STALLED`, with `FAIL` winning over the two stall verdicts when both fire.

5. **§15.8's `halt_latency_s` needs an owner-side halt record the log agent cannot see** in the two-file shape (there is no halt branch in §15.7/§15.8; §15.9 adds one). It is recorded in `verdict.json` as `null` and measured by the owner harness in `out/*/halts.jsonl` instead.

6. **Writer identity is a commit author, not a credential.** Locally both sides push to the same bare repo as the same unix user, so the pre-receive hook checks the declared author and the file's expected writer. That catches a second writer's tooling and a rewritten line, and it caught a real double writer during development (two log agent processes: `DENY append-only ... alerts.jsonl ... earlier bytes changed at offset 60`). It is not proof against a party that lies about its author; §15.3.2's filesystem ACLs and §15.9's per-party refs are the real control.

7. **Eight sources are synthetic.** There is no QEMU here, so the eight §15.1 sources are produced by `bin/producer.py` (payload + 10 s heartbeat + push) and the lane is a stand-in process. The branch, seq, heartbeat, ack, verdict and halt mechanics are the real ones.

8. **Loki (source 8) is a local file only.** Its push/query path needs a network endpoint, so the Loki mirror rule (3 failed pushes = halt) is not exercised.

9. **The §15.3 countdown/canary test is not implemented.** It is not in the sections this task names; the verdict fields it would fill are present and `null`-safe.

10. **`line_utc` is an added field on alert lines**, so alert latency against the triggering log line is measurable; the §15.8 alert shape does not carry it.


## 7. What this proof does not establish

- Anything about a real QEMU guest, adb, or GitHub-hosted runners.

- Cross-host clock behaviour: both sides ran on one host, so the 100 ms clock-offset preflight of §15.9 is trivially 0 and untested.

- Resistance to a party that deliberately forges its git author identity.

- Retention/deletion policy (§15.6) and the same-party experiment (§15.10).

## 8. Raw evidence index

| file | holds |
|---|---|
| `out/run-a/acks.jsonl` | one line per announce: announce_utc, ack_visible_utc, ack_latency_s |
| `out/run-a/ack-summary.json` | min / median / max / late count over the run |
| `out/run-a/verdict-history.jsonl` | every verdict the log agent pushed, with its checks |
| `out/run-a/local-seq.jsonl` | local log seq per source, sampled every 0.5 s |
| `out/run-a/halts.jsonl` | halt record: verdict, alert utc, halt utc, latency, notification utc |
| `out/run-a/notifications.jsonl` | the notification, written after the halt |
| `out/run-a/ledger.jsonl` | preflight: branch creation tips, protection state, roles |
| `out/run-b/nolog-result.jsonl` | wrapper exit code, refusal text, whether the command ran |
| `out/run-b/refusals.jsonl` | the refusal record the wrapper appended |
| `out/run-c/violations.jsonl` | each deliberate violation and the exact hook output |
| `out/run-c/verdict-history.jsonl` | the verifier's check lines (bypass scan, injected verdicts) |
| `out/run-d/hook-bypass.jsonl` | the rewrite pushed with the hook switched off |
| `out/run-d/verdict-history.jsonl` | the REWRITTEN_LINE check line that caught it |

