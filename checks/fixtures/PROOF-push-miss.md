# PROOF: CHK-PUSH-MISS

C4 is "Single missed push = INFRA_FAIL, halt only second consecutive". The publisher already wrote live-push.log but never counted a miss, so the increment is both halves: scripts/push-feed.sh (called by live_publish in lib.sh) records every attempt and classifies each failure, and checks/check_push_miss.py decides that record.

The record is readable on its own: `action=continue` on a single miss, `action=halt` on the second, each with its counters and the rule it answers. The two cases the parent asked for are here as lanes that could really have run - single-miss (one rejected push, the pass publishing again) and two-misses-halt (two in a row, the marker written).

The writer has its own test, tests/push-miss/test_push_miss.py, which drives push_feed with a git on PATH that fails and succeeds on a scripted plan: one miss then success, two misses, and a success between misses resetting the count - 3/3.

Run on 2026-12-22 with `bash checks/fixtures/proof_push_miss.sh` on this tree; the output is the check's own, pasted whole.

```
--- single-miss
    feed push: 4 pushed, peak consecutive misses 1, 0 halt line(s), marker not needed
    PROOF OK: exit 0 -
--- two-misses-halt
    feed push: 1 pushed, peak consecutive misses 2, 1 halt line(s), marker present
    PROOF OK: exit 0 -
--- missing
    FATAL CHK-PUSH-MISS PUSH-NOT-RECORDED: /tmp/lt/checks/fixtures/push-miss/missing/live-push.log is absent: the lane recorded no feed push
    PROOF OK: exit 2 PUSH-NOT-RECORDED
--- unmarked
    FATAL CHK-PUSH-MISS PUSH-INFRA-FAIL-UNMARKED: line 2 failed and no classified line follows it
    PROOF OK: exit 1 PUSH-INFRA-FAIL-UNMARKED
--- halted-on-first
    FATAL CHK-PUSH-MISS PUSH-HALTED-ON-FIRST: line 3 halts the pass at consecutive=1; C4 halts on the second
    PROOF OK: exit 1 PUSH-HALTED-ON-FIRST
--- halt-missing
    FATAL CHK-PUSH-MISS PUSH-HALT-MISSING: 2 consecutive pushes failed and no halt is recorded, so the pass ran on with no live record of itself
    PROOF OK: exit 1 PUSH-HALT-MISSING
--- unprovoked
    FATAL CHK-PUSH-MISS PUSH-HALT-UNPROVOKED: /tmp/lt/checks/fixtures/push-miss/unprovoked/live-state/push-halt exists and the record has no halt line, so the stop is unexplained
    PROOF OK: exit 1 PUSH-HALT-UNPROVOKED
--- counter-wrong
    FATAL CHK-PUSH-MISS PUSH-COUNTER-WRONG: line 3 says consecutive=2 but the attempts before it make it 1
    PROOF OK: exit 1 PUSH-COUNTER-WRONG
--- malformed
    FATAL CHK-PUSH-MISS PUSH-RECORD-MALFORMED: line 2 has no UTC stamp: HARNESS-LIVELOG-FAILED 51023913575 push rejected
    PROOF OK: exit 1 PUSH-RECORD-MALFORMED

proof: 9/9 cases behaved
```

## The writer, against a stubbed push

```
  one-miss: ok
  two-misses: ok
  resets: ok
3/3 cases pass
```
