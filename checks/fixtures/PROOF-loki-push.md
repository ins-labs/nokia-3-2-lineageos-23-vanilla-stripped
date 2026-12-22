# PROOF: CHK-LOKI-PUSH

B15 is "Loki push every line, scoped token vault-only; push failure 3x = halt". The lane's shipper wrote no record of any push, so the increment is both halves: scripts/loki-logcat.py now records every attempt in loki-push.log and halts on the third consecutive failure, and checks/check_loki_push.py decides that record. Each case below is a lane directory with one thing broken.

Two writers have their own test. tests/loki-push/test_loki_push.py runs scripts/loki-logcat.py itself against a stubbed opener (no network, no Grafana account): clean, recovers after two failures, and halts at three - 3/3.

Run on 2026-12-22 with `bash checks/fixtures/proof_loki_push.sh` on this tree; the output is the check's own, pasted whole.

```
--- clean
    loki push: 3 attempts recorded, 3 pushed, peak consecutive failures 0, captured=600 sent=600; the token is read from the vault only
    PROOF OK: exit 0 -
--- three-fails-halt
    loki push: 5 attempts recorded, 1 pushed, peak consecutive failures 3, captured=400 sent=200; the token is read from the vault only
    PROOF OK: exit 0 -
--- missing
    FATAL CHK-LOKI-PUSH LOKI-NOT-RECORDED: /tmp/lt/checks/fixtures/loki-push/missing/loki-push.log is absent: this lane recorded no Loki push attempt
    PROOF OK: exit 2 LOKI-NOT-RECORDED
--- push-off
    FATAL CHK-LOKI-PUSH LOKI-PUSH-OFF: the shipper says the push was off: Loki push off: no Loki endpoint configured; captured=0 lines in guest-logcat.txt
    PROOF OK: exit 2 LOKI-PUSH-OFF
--- counter-wrong
    FATAL CHK-LOKI-PUSH LOKI-COUNTER-WRONG: line 3 says consecutive_failures=1 after ok, but the attempts before it make it 0
    PROOF OK: exit 1 LOKI-COUNTER-WRONG
--- halt-missing
    FATAL CHK-LOKI-PUSH LOKI-HALT-MISSING: three consecutive pushes failed and no halt was recorded, so the pass ran on over a hole in its log
    PROOF OK: exit 1 LOKI-HALT-MISSING
--- halt-unprovoked
    FATAL CHK-LOKI-PUSH LOKI-HALT-UNPROVOKED: a halt is recorded but the attempts never reach three consecutive failures
    PROOF OK: exit 1 LOKI-HALT-UNPROVOKED
--- dropped
    FATAL CHK-LOKI-PUSH LOKI-LINES-DROPPED: captured=900 sent=600: lines were captured and never pushed, and the lane did not halt for it
    PROOF OK: exit 1 LOKI-LINES-DROPPED
--- malformed
    FATAL CHK-LOKI-PUSH LOKI-RECORD-MALFORMED: loki-push.log line 1 is missing captured,sent,pending,consecutive_failures,last_push: 2026-12-22T08:00:01Z source=guest-logcat result=ok batch=200
    PROOF OK: exit 1 LOKI-RECORD-MALFORMED
--- clean
    FATAL CHK-LOKI-PUSH LOKI-TOKEN-NOT-VAULT: harness.yml:3 gives LOKI_TOKEN a value that is not a vault secret
    PROOF OK: exit 1 LOKI-TOKEN-NOT-VAULT

proof: 10/10 cases behaved
```

## The writer, on a fake endpoint

```
  clean: ok
  recovers: ok
  halts: ok
3/3 cases pass
```
