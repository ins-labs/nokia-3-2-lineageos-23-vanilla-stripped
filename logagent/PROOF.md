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
| 21 | 0.35 | 1.671 | 2.981 | 2.87 | 0 |

First three rows of `out/run-a/acks.jsonl`:

```
{"ack_latency_s": 2.461, "ack_tip": "5e4abad34abc8e665e6a09ff43c1fd4b08d189b5", "ack_utc_self": "2026-12-22T04:22:51.362Z", "ack_visible_utc": "2026-12-22T04:22:51.506Z", "action_id": "A-0001", "announce_utc": "2026-12-22T04:22:49.045Z"}
{"ack_latency_s": 0.424, "ack_tip": "5e4abad34abc8e665e6a09ff43c1fd4b08d189b5", "ack_utc_self": "2026-12-22T04:22:51.362Z", "ack_visible_utc": "2026-12-22T04:22:51.506Z", "action_id": "A-0002", "announce_utc": "2026-12-22T04:22:51.082Z"}
{"ack_latency_s": 1.475, "ack_tip": "2ce9543f320cd25e632e5ab461afa278233984b3", "ack_utc_self": "2026-12-22T04:22:53.770Z", "ack_visible_utc": "2026-12-22T04:22:54.041Z", "action_id": "A-0003", "announce_utc": "2026-12-22T04:22:52.566Z"}
```

## 2. Tip advancement per cycle, branch seq vs local seq

Per cycle from `out/run-a/verdict-history.jsonl` (the verdict the log agent pushed) and `out/run-a/local-seq.jsonl` (the owner side's local log seq sampled every 0.5 s). `lag = branch last_seq - local last_seq` at the verdict's own utc. A negative lag means the branch is behind the local log, which is the 10 s push cadence; a positive lag would mean the branch carries lines the local log does not have, which is forgery.

| cycle | verdict | branches advancing | max lag (lines) | branch seq / local seq (qemu) |
|---|---|---|---|---|
| 1 | PASS | 8/8 | -3 | 2 / 7 |
| 2 | PASS | 8/8 | -5 | 13 / 19 |
| 3 | PASS | 8/8 | -1 | 22 / 32 |
| 4 | PASS | 8/8 | 0 | 41 / 44 |
| 5 | FAIL | 7/8 | 0 | 50 / 55 |
| 6 | FAIL | 7/8 | 0 | 57 / 57 |

All eight sources at cycle 4:

| source | branch tip | branch last_seq | local last_seq | lag (lines) | heartbeat age (s) |
|---|---|---|---|---|---|
| actions | 601e30d5c427 | 28 | 28 | 0 | 4.951 |
| dmesg | 08be5ce5a634 | 42 | 42 | 0 | 3.206 |
| heartbeat | ea9466070113 | 46 | 51 | -5 | 4.553 |
| logcat | f87fe097ad42 | 40 | 44 | -4 | 4.869 |
| loki | 0a805a4c790c | 41 | 44 | -3 | 4.334 |
| qemu | 62151d0b8601 | 41 | 44 | -3 | 4.481 |
| serial-hvc1 | 6b3f9ec49a81 | 40 | 44 | -4 | 4.793 |
| tombstone-anr | 33491f71a458 | 40 | 44 | -4 | 4.793 |

## 3. NO_LOG refusal (heartbeat stopped before the announce)

`run-b`: the `qemu` producer is stopped, the wrapper is asked to run an action 17 s later.

- wrapper exit code: `3`
- wrapper output: `NO_LOG qemu age=16.9s`
- command executed: `False` (marker file `A-NOLOG.mark` absent)
- announce lines before/after: `0` / `0` (nothing appended, so nothing to ack)
- refusal record: `{"action_id": "A-NOLOG", "announce_appended": false, "exact_command": "/bin/sh -c echo ran > /tmp/gsi-logagent-proof/run-f/executed/A-NOLOG.mark", "executed": false, "mono": 499.788, "refused": "NO_LOG", "sources": {"qemu": 16.88}, "utc": "2026-12-22T04:24:40.303Z"}`

## 4. FAIL halts with nobody in the path

`run-e`: after 21 announced actions, the `dmesg` capture is killed. The log agent's own cycle finds the dead heartbeat, pushes a halt alert, then the verdict; the owner harness sees it on its 2 s verdict poll and kills the lane before writing any notification.

- verdict: `FAIL`, alert utc `2026-12-22T04:23:44.890Z`, halt utc `2026-12-22T04:23:45.435Z`, **halt - alert = 0.545 s**
- lane killed: `True`, notification written after the halt: `2026-12-22T04:23:45.437Z` (chat in path: `False`)
- verdict tip: `6aabf5064883fd4f61e6b73ecaa18ac04b30d5e2`
- verdict checks at halt: `["FAIL CAPTURE_DEAD src=dmesg heartbeat_age_s=15.561", "FAIL LOG_BRANCH_STALLED src=dmesg tip=08be5ce5a634 unchanged two cycles"]`

The halt record has its own ref (`ins/halt/<run>`), so the log agent reads it on its next cycle and republishes the verdict with `halt_latency_s` filled in instead of null:

- verdict cycle 6 `FAIL`: `halt_latency_s = 0.545 s`, halt utc `2026-12-22T04:23:45.435Z` against alert utc `2026-12-22T04:23:44.890Z`, claimed `0.545`, ref `ins/halt/run-e` tip `3f3705f1d73a`

## 5. Deliberate violations, one per check

### cross-party-ref

- blocked: `True`
- exact output:

```
remote: DENY not-your-ref ref=refs/heads/ins/announce/run-g party=moos owner=ins reason="a party writes only its own ref (§15.9)"        
To /tmp/gsi-logagent-proof/run-g/origin.git
 ! [remote rejected] f77f760da9222e32cd78380d6051c1b25a22480a -> ins/announce/run-g (pre-receive hook declined)
error: failed to push some refs to '/tmp/gsi-logagent-proof/run-g/origin.git'
```

### force-push

- blocked: `True`
- exact output:

```
remote: DENY non-fast-forward ref=refs/heads/logs/run-g/qemu old=7a57c94fbbb7 new=30a62d6b2b73 reason="force-push forbidden on logs/*: history is append-only (§15.6)"        
To /tmp/gsi-logagent-proof/run-g/origin.git
 ! [remote rejected] 30a62d6b2b73a320eaa17c477ee76640957965b8 -> logs/run-g/qemu (pre-receive hook declined)
error: failed to push some refs to '/tmp/gsi-logagent-proof/run-g/origin.git'
```

### rewritten-line

- blocked: `False`
- exact output:

```
To /tmp/gsi-logagent-proof/run-g/origin.git
   7a57c94..0b0a864  0b0a8646e9e42d1e7db72f9ba074f15f0aacbc04 -> logs/run-g/qemu
```

### delete-and-recreate

- blocked: `True`
- exact output:

```
remote: DENY ref-recreated ref=refs/heads/moos/ack/run-g journal_tip=a2037eb30eea reason="a ref deleted out of band may not be recreated; history would be erased"        
To /tmp/gsi-logagent-proof/run-g/origin.git
 ! [remote rejected] 3835b95421437c9c65a2a4cc0d3f5764a9e472b9 -> moos/ack/run-g (pre-receive hook declined)
error: failed to push some refs to '/tmp/gsi-logagent-proof/run-g/origin.git'
```

### missing-ref-after-deletion

- halted: `True`, verdict `FAIL`, halt - alert = 1.794 s
- reason: `verdict FAIL`

### backdated-halt

- blocked: `True`
- exact output:

```
FAIL HALT_RECORD_BACKDATED halt_utc=2026-12-22T04:25:30.148Z alert_utc=2026-12-22T04:25:32.148Z (a halt cannot precede the alert that caused it)
```

### backdated-halt-halt

- halted: `True`, verdict `FAIL`, halt - alert = 1.766 s
- reason: `verdict FAIL`

### injected-verdict-STALLED_PIPE

- halted: `True`, verdict `STALLED_PIPE`, halt - alert = 1.477 s
- reason: `verdict STALLED_PIPE`
- log agent line: `INJECTED verdict=STALLED_PIPE (test-only, halts the owner's harness)`

### injected-verdict-LOG_BRANCH_STALLED

- halted: `True`, verdict `LOG_BRANCH_STALLED`, halt - alert = 1.156 s
- reason: `verdict LOG_BRANCH_STALLED`
- log agent line: `INJECTED verdict=LOG_BRANCH_STALLED (test-only, halts the owner's harness)`
- log agent line: `INJECTED verdict=LOG_BRANCH_STALLED (test-only, halts the owner's harness)`

### rewritten-line-hook-off

- blocked: `False`
- exact output:

```
not caught
```

### cross-party-ref

- blocked: `True`
- exact output:

```
remote: DENY not-your-ref ref=refs/heads/ins/announce/run-g party=moos owner=ins reason="a party writes only its own ref (§15.9)"        
To /tmp/gsi-logagent-proof/run-g/origin.git
 ! [remote rejected] f926b949718670ac1a6938403fc1b71813a85805 -> ins/announce/run-g (pre-receive hook declined)
error: failed to push some refs to '/tmp/gsi-logagent-proof/run-g/origin.git'
```

### force-push

- blocked: `True`
- exact output:

```
remote: DENY non-fast-forward ref=refs/heads/logs/run-g/qemu old=bdf16abbf763 new=0ad9492e10c9 reason="force-push forbidden on logs/*: history is append-only (§15.6)"        
To /tmp/gsi-logagent-proof/run-g/origin.git
 ! [remote rejected] 0ad9492e10c9a3b8a0c5349a560f2a2443c19d86 -> logs/run-g/qemu (pre-receive hook declined)
error: failed to push some refs to '/tmp/gsi-logagent-proof/run-g/origin.git'
```

### rewritten-line

- blocked: `True`
- exact output:

```
remote: DENY append-only ref=refs/heads/logs/run-g/qemu file=qemu.log commit=690268dd2997 detail="earlier bytes changed at offset 56" reason="history is append-only; a rewritten line is forged evidence (§15.6/§15.9)"        
To /tmp/gsi-logagent-proof/run-g/origin.git
 ! [remote rejected] 690268dd29976c448c48d4150c65ef6d16e3b5a5 -> logs/run-g/qemu (pre-receive hook declined)
error: failed to push some refs to '/tmp/gsi-logagent-proof/run-g/origin.git'
```

### delete-and-recreate

- blocked: `True`
- exact output:

```
remote: DENY ref-recreated ref=refs/heads/moos/ack/run-g journal_tip=a5b970349d82 reason="a ref deleted out of band may not be recreated; history would be erased"        
To /tmp/gsi-logagent-proof/run-g/origin.git
 ! [remote rejected] ec0e11de630105872ac6875155e71a3a927483f8 -> moos/ack/run-g (pre-receive hook declined)
error: failed to push some refs to '/tmp/gsi-logagent-proof/run-g/origin.git'
```

### missing-ref-after-deletion

- halted: `False`, verdict `None`, halt - alert = None s

### backdated-halt

- blocked: `False`
- exact output:

```
no alert to cite
```

### backdated-halt-halt

- halted: `False`, verdict `None`, halt - alert = None s

### injected-verdict-STALLED_PIPE

- halted: `True`, verdict `None`, halt - alert = None s
- log agent line: `INJECTED verdict=STALLED_PIPE (test-only, halts the owner's harness)`

### injected-verdict-LOG_BRANCH_STALLED

- halted: `True`, verdict `None`, halt - alert = None s
- log agent line: `INJECTED verdict=LOG_BRANCH_STALLED (test-only, halts the owner's harness)`
- log agent line: `INJECTED verdict=LOG_BRANCH_STALLED (test-only, halts the owner's harness)`

### rewritten-line-hook-off

- blocked: `True`
- exact output:

```
FAIL REWRITTEN_LINE src=logcat line=1 offset=27
```

### cross-party-ref

- blocked: `True`
- exact output:

```
remote: DENY not-your-ref ref=refs/heads/ins/announce/run-g party=moos owner=ins reason="a party writes only its own ref (§15.9)"        
To /tmp/gsi-logagent-proof/run-g/origin.git
 ! [remote rejected] 6ff93427cc66d828e315539130ac40a2c95f17a0 -> ins/announce/run-g (pre-receive hook declined)
error: failed to push some refs to '/tmp/gsi-logagent-proof/run-g/origin.git'
```

### force-push

- blocked: `True`
- exact output:

```
remote: DENY non-fast-forward ref=refs/heads/logs/run-g/qemu old=c3ec884d452e new=d91ec27eb6f1 reason="force-push forbidden on logs/*: history is append-only (§15.6)"        
To /tmp/gsi-logagent-proof/run-g/origin.git
 ! [remote rejected] d91ec27eb6f127be4b0d0e5bb570b73ec9f1140e -> logs/run-g/qemu (pre-receive hook declined)
error: failed to push some refs to '/tmp/gsi-logagent-proof/run-g/origin.git'
```

### rewritten-line

- blocked: `True`
- exact output:

```
remote: DENY append-only ref=refs/heads/logs/run-g/qemu file=qemu.log commit=3f9517d1bb61 detail="earlier bytes changed at offset 57" reason="history is append-only; a rewritten line is forged evidence (§15.6/§15.9)"        
To /tmp/gsi-logagent-proof/run-g/origin.git
 ! [remote rejected] 3f9517d1bb6179dac8a2dc88693cb631ff145424 -> logs/run-g/qemu (pre-receive hook declined)
error: failed to push some refs to '/tmp/gsi-logagent-proof/run-g/origin.git'
```

### delete-and-recreate

- blocked: `True`
- exact output:

```
remote: DENY ref-recreated ref=refs/heads/moos/ack/run-g journal_tip=41f15f82bc85 reason="a ref deleted out of band may not be recreated; history would be erased"        
To /tmp/gsi-logagent-proof/run-g/origin.git
 ! [remote rejected] 8c6b038f82ea502afb931c993a04798da64531e1 -> moos/ack/run-g (pre-receive hook declined)
error: failed to push some refs to '/tmp/gsi-logagent-proof/run-g/origin.git'
```

### missing-ref-after-deletion

- halted: `True`, verdict `FAIL`, halt - alert = 2.42 s
- reason: `verdict FAIL`

### real-fail-first

- halted: `True`, verdict `FAIL`, halt - alert = 1.978 s
- reason: `verdict FAIL`

### backdated-halt

- blocked: `True`
- exact output:

```
FAIL HALT_RECORD_BACKDATED halt_utc=2026-12-22T04:46:19.215Z alert_utc=2026-12-22T04:46:21.215Z (a halt cannot precede the alert that caused it)
```

### backdated-halt-halt

- halted: `True`, verdict `FAIL`, halt - alert = 1.164 s
- reason: `verdict FAIL`

### injected-verdict-STALLED_PIPE

- halted: `True`, verdict `STALLED_PIPE`, halt - alert = 0.675 s
- reason: `verdict STALLED_PIPE`
- log agent line: `INJECTED verdict=STALLED_PIPE (test-only, halts the owner's harness)`

### injected-verdict-LOG_BRANCH_STALLED

- halted: `True`, verdict `LOG_BRANCH_STALLED`, halt - alert = 0.649 s
- reason: `verdict LOG_BRANCH_STALLED`
- log agent line: `INJECTED verdict=LOG_BRANCH_STALLED (test-only, halts the owner's harness)`
- log agent line: `INJECTED verdict=LOG_BRANCH_STALLED (test-only, halts the owner's harness)`

### rewritten-line-hook-off

- blocked: `True`
- exact output:

```
FAIL REWRITTEN_LINE src=logcat line=1 offset=27
```

### rewritten-line with the hook switched off (verifier catches it)

- pushed with the hook disabled: `True` (commit `92ae098a93297c02ef44d0b22a16a58118925094`)
- verifier check line: `FAIL REWRITTEN_LINE src=logcat line=1 offset=27`
- halt: verdict `FAIL`, halt - alert = 1.978 s
- halt: verdict `FAIL`, halt - alert = 1.164 s
- halt: verdict `STALLED_PIPE`, halt - alert = 0.675 s
- halt: verdict `LOG_BRANCH_STALLED`, halt - alert = 0.649 s
- halt: verdict `FAIL`, halt - alert = 1.677 s

## 6. Install on any host

`logagent/install.sh` takes a repo, a party and a work dir and needs nothing but python3 and git: no root, no docker, no pip, no network beyond the repo. Every host-specific value is a flag or an env var with a default (`AGENT_REPO`, `AGENT_REF`, `AGENT_PARTY`, `AGENT_WORK`, `AGENT_RUN`, `AGENT_ORIGIN`, `AGENT_ATTEMPT`), so nothing is tied to the machine the proof ran on. It writes `agent.env`, `bin/announce-exec` and `bin/logagent`; `--check` then verifies the install and prints one line per item.

The host must provide: **python3 >= 3.8**, **git >= 2.20**, a POSIX `sh`, a readable `/proc/<pid>/environ` (the bypass scan), a writable work dir, and read access to the attempt's origin. No root, and no network beyond that origin.

Observed here, from `install.sh --check`:

```
OK      python3 >= 3.8 (Python 3.10.12)
OK      git >= 2.20 (2.34.1)
OK      /proc readable (bypass scan)
OK      code logagent/bin/logagent.py
OK      wrapper /tmp/agent-install/bin/announce-exec
OK      attempt config /tmp/gsi-logagent-proof/run-e/config.json
OK      origin reachable (/tmp/gsi-logagent-proof/run-e/origin.git)
OK      ref ins/announce/run-e
OK      8 log branches for run-e
CHECK PASS
```

A missing piece names itself instead of dying:

```
MISSING ref: ins/announce/run-zzz is not on the origin
MISSING log branches: 0 of 8 for run-zzz
CHECK FAIL: 5 item(s) missing (above)
MISSING origin: /tmp/nope.git is not reachable with the credentials on this host
MISSING attempt config: <dir>/config.json is absent (the attempt's preflight writes it)
```

## 7. What the spec left open, and what I chose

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


## 8. What this proof does not establish

- Anything about a real QEMU guest, adb, or GitHub-hosted runners.

- Cross-host clock behaviour: both sides ran on one host, so the 100 ms clock-offset preflight of §15.9 is trivially 0 and untested.

- Resistance to a party that deliberately forges its git author identity.

- Retention/deletion policy (§15.6) and the same-party experiment (§15.10).

- That a hosted origin can enforce the hook: on a local bare repo we install it, and on a hosted origin the same rules have to be the host's ref rules or a server-side hook. That install is not proven here.

- The agent on a runner image other than this host: `install.sh --check` states what the image must provide, but it has not been run on that image.

## 9. Raw evidence index

| file | holds |
|---|---|
| `out/run-e/acks.jsonl` | one line per announce: announce_utc, ack_visible_utc, ack_latency_s |
| `out/run-e/ack-summary.json` | min / median / max / late count over the run |
| `out/run-e/verdict-history.jsonl` | every verdict the log agent pushed, with its checks |
| `out/run-e/local-seq.jsonl` | local log seq per source, sampled every 0.5 s |
| `out/run-e/halts.jsonl` | halt record: verdict, alert utc, halt utc, latency, notification utc |
| `out/run-e/notifications.jsonl` | the notification, written after the halt |
| `out/run-e/ledger.jsonl` | preflight: branch creation tips, protection state, roles |
| `out/run-f/nolog-result.jsonl` | wrapper exit code, refusal text, whether the command ran |
| `out/run-f/refusals.jsonl` | the refusal record the wrapper appended |
| `out/run-g/violations.jsonl` | each deliberate violation and the exact hook output |
| `out/run-g/verdict-history.jsonl` | the verifier's check lines (bypass scan, injected verdicts) |
| `out/run-h/hook-bypass.jsonl` | the rewrite pushed with the hook switched off |
| `out/run-e/halt-latency-observed.jsonl` | the verdict carrying halt_latency_s after the halt ref |
| `out/run-h/violations.jsonl` | backdated halt, injected verdicts, hook-off rewrite |
| `out/run-h/verdict-history.jsonl` | the REWRITTEN_LINE check line that caught it |


## 9. §15.3 countdown machinery (2026-12-22)

    CHK=<rule-enforcement tree>/checks/check_logtest.py sh fixtures/proof_cycles.sh <case>

Each case is a fresh local origin, a real lane (eight forwarders, the lane
process, the log agent, the verifier), and CHK-LOGTEST run on that lane's own
artefacts — not on a fixture built for the check. Measured this session:

| case | fault planted | the verifier's own verdict | CHK-LOGTEST on the same lane |
|---|---|---|---|
| `none` | no verifier at all (the state before this work) | — | FAIL `CYCLE-MISSING` |
| `noreply` | log agent started with `--no-replies`, reply timeout 8 s | FAIL `NO-REPLY` (cycle 1) | FAIL `REPLY-MISSING` |
| `canary` | `--drop-canary qemu`: the nonce never reaches `qemu.log` | FAIL `CANARY-MISSING src=qemu` | FAIL `CANARY-MISSING src=qemu` |
| `forge` | `--forge-lines`: reply line 5 altered | FAIL `PREFIX-MISMATCH src=serial-hvc1` | FAIL `PREFIX-MISMATCH src=serial-hvc1` |
| `epoch` | `--stale-epoch`: reply answers epoch `e1-stale` | FAIL `EPOCH-STALE` | PASS (the check has no epoch notion) |
| `overrun` | `--body-delay 65` with `--enforce-max 60`: cycle 2 opens 68.3 s after cycle 1 | FAIL `CYCLE-OVERRUN` (cycle 2) | PASS (the check has no upper bound) |
| `interval-floor` | planted copy of the clean run: cycle 2's `zero_mono` moved 40 s earlier | — | FAIL `CYCLE-INTERVAL` (20.0 s) |
| `clean` | none | PASS cycle 1, PASS cycle 2, zeros 60.0 s apart | PASS `sources=8 cycles=2 span=71.9s` |

Verifier selftest on a fake clock: 8/8 — zeros in band, 29 s, 601 s, both at
once, a narrowed band, and three refused bands (`[29,600]`, `[60,601]`,
`[60,59]`).

The clean lane, per cycle: eight sources reported, `seq`/`off` byte-bounded,
`latency_s` 0.2-3.5 s (canary to report), every source advancing between
cycles, and the reply carrying the challenge's epoch. The countdown itself is
visible to the harness in `cycle-watch.jsonl`, read from the challenge files
rather than told.

What this establishes: the countdown exists and closes on a verdict the
harness reads and halts on; each of the four parts (countdown, nonce, reply,
epoch) has a made-to-fail case naming its own fault, and the same fault is
named by the check where the check has a name for it; a clean lane's artefacts
pass CHK-LOGTEST unchanged.

What it does not establish:

- The 600 s end of B5 was proved on a narrowed band (`--enforce-max 60`) so the
  detector fires in a minute instead of ten. It is the same code path and the
  plan's 60-600 s is the default, but the ten-minute real run has not been made.
- CHK-LOGTEST does not enforce B5's upper bound at all: the `overrun` lane
  (cycle 2 at 68.3 s, legal) and a copy with a 620 s gap both pass the check.
  Only the ≥60 s floor is decided. That is a one-line addition in
  `checks/check_logtest.py`, which is not this branch's file.
- The 15 s canary-to-report bound and the 60 s reply timeout are decided by the
  verifier, not by the check; the check sees only the artefacts.
- One host, both parties: §15.3.2's permission separation (agent read-only on
  `logs/`, writable only on `replies/`) is by directory here, not by uid or ACL.
- The `epoch` is the attempt's context epoch from the config; this build has no
  context protocol to change it mid-attempt, so `EPOCH-STALE` is proved against
  an injected stale reply, not against a real epoch roll.
