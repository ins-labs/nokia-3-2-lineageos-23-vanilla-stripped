# Rules with no mechanical check

coverage: 0/79 rows of the plan are enforced by a check that exists in this repository and that a workflow runs.

69 rows are unenforced: 19 the plan declares UNENFORCED, 2 name a check the plan marks as not landed, 48 name a check that does not exist here.
10 more rows name a field, function or symbol instead of a check.

## Unenforced

- `A1` No execution before Muhammad's explicit go; stop orders bind at stated scope, never widened to Slack, never narrowed: the plan marks it UNENFORCED
- `A13` Invalid index never run: `export ro.*`, post-boot `setprop ro.*`, `-enable-kvm`, `pm disable com.android.phone` alone, `screencap -d 0`, SMP3, noramfb: the plan marks it UNENFORCED
- `A16` Progress = same-artifact triple (run + pixel verdict + suite line, one hash); terminal states only: the plan marks it UNENFORCED
- `A17` Discard variant after 2 gate failures, no improvement twice: the plan marks it UNENFORCED
- `A18` Suite exit=1 fail=0 skip>0 = UNPROVEN, not FAILED; SKIP = defect, fix by producing evidence: the plan marks it UNENFORCED
- `A5` Steps in order; cheapest checks (binderfs, VNDK ablation, input→pixel) before guest changes: the plan marks it UNENFORCED
- `A6` Stability before realtime before drawing; no demo before prerequisites: the plan marks it UNENFORCED
- `B16` Guest logcat forwarder must not print every line during boot (CPU starvation): the plan marks it UNENFORCED
- `E1` Moos leads, distributes roles/attempts; both join attempts: the plan marks it UNENFORCED
- `E10` Secrets vault-only, never repo/chat; scoped tokens narrow, bootstrap full: the plan marks it UNENFORCED
- `E11` No fixed automated Slack replies; relay verbatim, Moos writes substance: the plan marks it UNENFORCED
- `E12` After 5+5, Moos+Ins discuss measurements and decide mode; Muhammad gets outcome: the plan marks it UNENFORCED
- `E2` Moos↔Ins English only; Slack replies always, no silence either side: the plan marks it UNENFORCED
- `E3` Verify Ins claims against sources; never relay as fact: the plan marks it UNENFORCED
- `E4` Ins-relayed orders confirmed with Muhammad at the time: the plan marks it UNENFORCED
- `E5` Chase Ins at 15 min; first miss reported to Muhammad at once: the plan marks it UNENFORCED
- `E6` Pictures important only, never black/launcher/boot frames: the plan marks it UNENFORCED
- `E7` Every timing claim carries artifact + exact line: the plan marks it UNENFORCED
- `E8` Phase named in every boot claim; base-VM boot_completed ≠ image boot: the plan marks it UNENFORCED
- `A14` Stability = no pid churn 15 min + Settings focused 60 s + Settings pixels + no ANR frame: the plan marks the check as not landed
- `A7` One named variable per lane; clone configs rejected mechanically: the plan marks the check as not landed
- `A10` G-05 winning config present in every non-ablation lane (statsd-only LD_LIBRARY_PATH + `ro.vndk.version=34`): the named check is not landed in this repository: g05-present
- `A11` Harness pin = recorded baseline; pin bump is its own variable, never bundled with dispatch fix: the named check is not landed in this repository: harness-pin
- `A12` x86 forbidden, arm64 only, TCG no KVM: the named check is not landed in this repository: runner-label
- `A15` Realtime = post-boot-chosen input → pixel change; scripted taps/root shell insufficient: the named check is not landed in this repository: input-pixel
- `A2` STEP-00 suite fix + gate before anything downstream: the named check is not landed in this repository: fixtures-4of4, suite-frame-dialog
- `A3` STEP-01 baseline = post-rebase commit, never `0259ddea`: the named check is not landed in this repository: baseline-pin
- `A4` STEP-02 remove 30,000-byte floor; frame PASS = `frame_code in (0,1)`, never 500-edge rule: the named check is not landed in this repository: fixtures-4of4
- `A9` Phase doom: boot 900 s, settle +1800 s, cap 2700 s: the named check is not landed in this repository: phase-doom
- `B1` No attempt starts/continues unless all 8 log sources live line-by-line; failure halts, lane killed: the named check is not landed in this repository: logtest.py
- `B10` Verifier crash = FAIL; watchdog `verifier.alive` age >20 s or PID dead = FAIL/kill: the named check is not landed in this repository: verifier-watchdog
- `B11` STALLED_PIPE byte-counter watchdog every 5 s; heartbeat-only advancement = FAIL: the named check is not landed in this repository: stalled-pipe
- `B12` Log agent read-only on logs/, writable replies/ only; cross-write probe must fail pre-lane: the named check is not landed in this repository: acl-probe
- `B13` verdict.json atomic every cycle, full schema; missing/stale/unparseable/absent field = FAIL: the named check is not landed in this repository: verdict-schema
- `B14` Instant reactions per source (ANR, panic, OOM, reset, pid churn, tombstone) same pass: the named check is not landed in this repository: alert-latency
- `B15` Loki push every line, scoped token vault-only; push failure 3x = halt: the named check is not landed in this repository: loki-push
- `B2` Exactly 8 sources: serial-hvc1, logcat, dmesg, tombstone-anr, qemu, actions, heartbeat, loki; missing file = FAIL, never quiet source: the named check is not landed in this repository: log_liveness
- `B3` Per-line seq+offset+host-mono prefix; seq gap = FAIL: the named check is not landed in this repository: seq-gap
- `B5` Countdown: first cycle 1 s, later random 60–600 s; at zero last-5 lines of EVERY log ASAP: the named check is not landed in this repository: logtest.py
- `B6` Last-5 byte-for-byte within reported offset prefix; mismatch = fabricated/stale = FAIL: the named check is not landed in this repository: prefix-compare
- `B7` Random nonce canary per source per cycle; missing = FAIL: the named check is not landed in this repository: canary
- `B8` Latency: host p95 ≤5 s, guest p95 ≤15 s, hard FAIL >15 s, no reply 60 s = FAIL; p50/p95 recorded: the named check is not landed in this repository: latency-tier
- `B9` Host monotonic is only latency clock; guest timestamps never subtracted: the named check is not landed in this repository: clock-domain
- `C10` Per-party refs exactly 4: announce/ack/verdict/halt, one writer each, party-first: the named check is not landed in this repository: ref-count
- `C11` Cross-party log agent always; same-party = preflight FAIL except 5 recorded experiment attempts: the named check is not landed in this repository: assignment-record
- `C14` Both log agents deployment-proven pre-lane (test ack, verdict, 1 s challenge byte-exact): the named check is not landed in this repository: deployment-preflight
- `C15` Verdict branch sole writer log agent; owner write = FAIL: the named check is not landed in this repository: verdict-writer
- `C17` Missing/stale/unparseable verdict = FAIL halt; silence never health: the named check is not landed in this repository: verdict-stale
- `C18` Experiment 5+5: identical conditions, assignment sole variable, INFRA_FAIL replaced, metrics LLM-free from branches, decision before attempt 11, tie = cross-party: the named check is not landed in this repository: experiment-ledger
- `C2` Push every 60 s or 64 KiB, flush+fsync before commit, exact snapshot: the named check is not landed in this repository: tip-advance
- `C3` Fast-forward only; force-push/amend/rebase/squash/truncate = tampering = FAIL: the named check is not landed in this repository: non-ff-deny
- `C4` Single missed push = INFRA_FAIL, halt only second consecutive: the named check is not landed in this repository: push-miss-count
- `C5` Branch protection state recorded pre-lane; creation/deletion ledger-recorded; retention PASS 14 d / FAIL 90 d: the named check is not landed in this repository: protection-record
- `C6` Every action announced before execution, second-precision UTC+mono, exact command, expected effect: the named check is not landed in this repository: announce-before-exec
- `C7` NO_LOG gate: any source heartbeat >15 s/missing → wrapper refuses, command not executed: the named check is not landed in this repository: no-log-gate
- `C8` Wrapper-only execution; bypass scan per cycle, unreadable = UNANNOUNCED-CANNOT-PROVE = FAIL: the named check is not landed in this repository: bypass_scan
- `D1` context.jsonl append-only, single writer log agent; submissions handshake, unmatched = FAIL: the named check is not landed in this repository: ctxverify.py --submissions
- `D10` Withdraw own entry only, pre-gate, corrects cited actions: the named check is not landed in this repository: check_corrects
- `D11` Taint: correcting entry cites action_ids; tainted results never count: the named check is not landed in this repository: taint-out
- `D12` Standing section cap 150 lines/16,384 B; journal unbounded: the named check is not landed in this repository: section-cap
- `D13` Cross-review first; self-merge only after 300 s measured timeout, verifier exit 0 still required: the named check is not landed in this repository: merge-timestamp
- `D14` Random probe ≤1/epoch off halt path; 2 misses = halt: the named check is not landed in this repository: probe-record
- `D2` RACE.md sole rendered view, once per epoch, never hand-edited: the named check is not landed in this repository: render-byte-compare
- `D5` Evidence resolvable only: 40-hex commit+path+line hash, or verdict cycle; else rejected/tainted: the named check is not landed in this repository: evidence-validate
- `D6` Epoch prefix-pinned reads; epoch filter forbidden: the named check is not landed in this repository: pinned_prefix
- `D7` Announce cites ctx_epoch/head/lines; PASS Standing/Proven lines only: the named check is not landed in this repository: check_announce
- `D8` Canary per epoch, Standing/Proven claim lines only, all 3 report verbatim before acting: the named check is not landed in this repository: check_canary
- `D9` Dispute: partial block, timeout-exempt, Muhammad rules, resolver picks ruled claim verbatim: the named check is not landed in this repository: dispute-gate
- `E9` Root-only files in both GSI repos: the named check is not landed in this repository: root-only

## Enforced by a symbol, not a check

- `A8` Control lane pinned: arm64, 4 cores, `-m 8192`, ramfb 1280x800; 12288 wave-2 only: names `config_sha`
- `B4` Heartbeat every 10 s/source; age >15 s = FAIL; cycle-start age >60 s = FAIL before challenge: names `alive()`
- `C1` Branch per log source per attempt: exactly 8 `logs/<run>/<source>`, orphan, one file, first heartbeat pre-lane: names `log_branches`
- `C12` Verifier runs log-agent side, never owner side; identity in verdict: names `verifier_party`
- `C13` Clock offset ≤100 ms preflight, recorded: names `clock_offset_ms`
- `C16` FAIL/halt alert stops lane same pass before any chat; halt latency ≤15 s: names `halt_latency_s`
- `C9` Ack measured never blocking; ack ≤5 s, late/missing fails cycle; ack before announce = FAIL: names `ack_latency_s`
- `D15` Defined-but-uncalled check = violation; bare verifier run = FAIL: names `ctxverify main()`
- `D3` Only proven supersedes proven; unproven never authority, opens dispute: names `contradictions()`
- `D4` prev_sha256 chain incl. trailing newline; break = FAIL: names `load_entries()`
