# PROOF: CHK-TIP-ADVANCE

C2 is "Push every 60 s or 64 KiB, flush+fsync before commit, exact snapshot". The history the rule is about is the run's own feed branch, `run-logs/<run_id>`, which `scripts/live-log.sh` commits and pushes on an interval. `checks/capture_tips.sh` turns that branch into one line per commit (parent, committer time, size, blob sha256, and the sha256 of its first `min(size, prev size)` bytes), and the check reads the lines. Each case below is a real throwaway branch with the pushes C2 talks about, built by `checks/fixtures/tip-advance/make_capture.sh`, so both halves are exercised: a capture that stopped reading would fail the refusals as loudly as a check that stopped deciding.

Run on 2026-12-22 with `bash checks/fixtures/proof_tip_advance.sh` on this tree; the output is the check's own, pasted whole.

```
--- pass-control
    branch:   main path logs/run-1-control.log
    commits:  5, 80s of committer time, 5120 bytes at the tip
    pace:     4 pair(s) within 60s, 0 within 65536 bytes, 0 quiet gap(s); longest gap 20s, largest push 1024 bytes
    NOTE CHK-TIP-ADVANCE the capture is the branch's own history, read by checks/capture_tips.sh: this check decides when bytes were published and that the file only grew, not when they were written, and it cannot see a force-push that left a linear chain behind it
    PASS CHK-TIP-ADVANCE 5 pushes, every one on time or on size, every one an append, one line of commits, at /tmp/tmp.T1iQG3N6Cr/pass-control/capture.tsv
    PROOF OK: exit 0 -
--- single-commit
    branch:   main path logs/run-1-control.log
    commits:  1, 0s of committer time, 1024 bytes at the tip
    pace:     0 pair(s) within 60s, 0 within 65536 bytes, 0 quiet gap(s); longest gap 0s, largest push 0 bytes
    NOTE CHK-TIP-ADVANCE the capture is the branch's own history, read by checks/capture_tips.sh: this check decides when bytes were published and that the file only grew, not when they were written, and it cannot see a force-push that left a linear chain behind it
    PASS CHK-TIP-ADVANCE 1 pushes, every one on time or on size, every one an append, one line of commits, at /tmp/tmp.T1iQG3N6Cr/single-commit/capture.tsv
    PROOF OK: exit 0 -
--- big-jump
    branch:   main path logs/run-1-control.log
    commits:  3, 140s of committer time, 102048 bytes at the tip
    pace:     1 pair(s) within 60s, 1 within 65536 bytes, 0 quiet gap(s); longest gap 120s, largest push 100000 bytes
    NOTE CHK-TIP-ADVANCE the capture is the branch's own history, read by checks/capture_tips.sh: this check decides when bytes were published and that the file only grew, not when they were written, and it cannot see a force-push that left a linear chain behind it
    PASS CHK-TIP-ADVANCE 3 pushes, every one on time or on size, every one an append, one line of commits, at /tmp/tmp.T1iQG3N6Cr/big-jump/capture.tsv
    PROOF OK: exit 0 -
--- quiet-gap
    branch:   main path logs/run-1-control.log
    commits:  4, 160s of committer time, 3072 bytes at the tip
    pace:     2 pair(s) within 60s, 0 within 65536 bytes, 1 quiet gap(s); longest gap 120s, largest push 1024 bytes
    NOTE CHK-TIP-ADVANCE capture:6 follows a 120s gap and published nothing: no bytes were committed in that gap, so no push was due. The capture cannot see when bytes were written, only when they were published
    NOTE CHK-TIP-ADVANCE the capture is the branch's own history, read by checks/capture_tips.sh: this check decides when bytes were published and that the file only grew, not when they were written, and it cannot see a force-push that left a linear chain behind it
    PASS CHK-TIP-ADVANCE 4 pushes, every one on time or on size, every one an append, one line of commits, at /tmp/tmp.T1iQG3N6Cr/quiet-gap/capture.tsv
    PROOF OK: exit 0 -
--- gap-too-long
    branch:   main path logs/run-1-control.log
    commits:  4, 160s of committer time, 4096 bytes at the tip
    pace:     2 pair(s) within 60s, 0 within 65536 bytes, 0 quiet gap(s); longest gap 120s, largest push 1024 bytes
    NOTE CHK-TIP-ADVANCE the capture is the branch's own history, read by checks/capture_tips.sh: this check decides when bytes were published and that the file only grew, not when they were written, and it cannot see a force-push that left a linear chain behind it
    FATAL CHK-TIP-ADVANCE TIP-GAP-LATE capture:6 published 1024 bytes 120s after the push before it: C2 gives a push 60 s or 64 KiB, and this one took 120s to publish less than the size bound. Those bytes sat unpublished past the clock
    CHK-TIP-ADVANCE: the feed branch did not advance as C2 asks (TIP-GAP-LATE)
    PROOF OK: exit 1 TIP-GAP-LATE
--- not-append-only
    branch:   main path logs/run-1-control.log
    commits:  3, 40s of committer time, 10 bytes at the tip
    pace:     2 pair(s) within 60s, 0 within 65536 bytes, 0 quiet gap(s); longest gap 20s, largest push 1024 bytes
    NOTE CHK-TIP-ADVANCE the capture is the branch's own history, read by checks/capture_tips.sh: this check decides when bytes were published and that the file only grew, not when they were written, and it cannot see a force-push that left a linear chain behind it
    FATAL CHK-TIP-ADVANCE TIP-NOT-APPEND-ONLY capture:6 is 10 bytes and the row above it is 2048: the published log shrank, so it was rewritten rather than appended to
    CHK-TIP-ADVANCE: the feed branch did not advance as C2 asks (TIP-NOT-APPEND-ONLY)
    PROOF OK: exit 1 TIP-NOT-APPEND-ONLY
--- chain-broken
    branch:   main path logs/run-1-control.log
    commits:  5, 50s of committer time, 3072 bytes at the tip
    pace:     4 pair(s) within 60s, 0 within 65536 bytes, 0 quiet gap(s); longest gap 20s, largest push 1024 bytes
    NOTE CHK-TIP-ADVANCE the capture is the branch's own history, read by checks/capture_tips.sh: this check decides when bytes were published and that the file only grew, not when they were written, and it cannot see a force-push that left a linear chain behind it
    FATAL CHK-TIP-ADVANCE TIP-CHAIN-BROKEN capture:6 has parent 87f5a5286ae8, and the row above it is 7c6f7dda3a4b: the feed branch is not one line of commits (a merge, a rebase or a second root), so the published log is not one stream of appends
    FATAL CHK-TIP-ADVANCE TIP-CHAIN-BROKEN capture:7 has parent 7c6f7dda3a4b, and the row above it is 572807e0ea68: the feed branch is not one line of commits (a merge, a rebase or a second root), so the published log is not one stream of appends
    CHK-TIP-ADVANCE: the feed branch did not advance as C2 asks (TIP-CHAIN-BROKEN)
    PROOF OK: exit 1 TIP-CHAIN-BROKEN
--- clock-backwards
    branch:   main path logs/run-1-control.log
    commits:  3, 20s of committer time, 3072 bytes at the tip
    pace:     1 pair(s) within 60s, 0 within 65536 bytes, 0 quiet gap(s); longest gap 40s, largest push 1024 bytes
    NOTE CHK-TIP-ADVANCE the capture is the branch's own history, read by checks/capture_tips.sh: this check decides when bytes were published and that the file only grew, not when they were written, and it cannot see a force-push that left a linear chain behind it
    FATAL CHK-TIP-ADVANCE TIP-CLOCK-BACKWARDS capture:6 is 20s before the row above it: the branch's own committer times do not move forward, so no gap in this capture can be read as a delay
    CHK-TIP-ADVANCE: the feed branch did not advance as C2 asks (TIP-CLOCK-BACKWARDS)
    PROOF OK: exit 1 TIP-CLOCK-BACKWARDS
--- empty-branch
    FATAL CHK-TIP-ADVANCE TIP-CAPTURE-EMPTY /tmp/tmp.T1iQG3N6Cr/empty-branch/capture.tsv holds no commit row: an empty capture is not a lane that pushed nothing, it is a capture that read nothing
    PROOF OK: exit 2 TIP-CAPTURE-EMPTY
--- unparseable.tsv
    FATAL CHK-TIP-ADVANCE TIP-CAPTURE-UNPARSEABLE capture:5 has a committer time or a size that is not an integer: 'bbbb\taaaa\tnot-a-number\t2048\tabc\tabc'
    PROOF OK: exit 2 TIP-CAPTURE-UNPARSEABLE
--- stale-tip.tsv
    FATAL CHK-TIP-ADVANCE TIP-CAPTURE-STALE the capture names tip cccc and its last row is bbbb: a partial read of the branch cannot say what came after it
    PROOF OK: exit 2 TIP-CAPTURE-STALE
--- does-not-exist.tsv
    FATAL CHK-TIP-ADVANCE TIP-CAPTURE-MISSING /tmp/tmp.T1iQG3N6Cr/does-not-exist.tsv is not a file: C2 cannot be decided without the feed branch's own commit log
    PROOF OK: exit 2 TIP-CAPTURE-MISSING
--- the capture refuses a branch that is not there
    FATAL CHK-TIP-ADVANCE CAPTURE-BRANCH run-logs/does-not-exist is not a commit in /tmp/tmp.T1iQG3N6Cr/pass-control/repo
    PROOF OK: exit 2 CAPTURE-BRANCH

13/13 cases behaved
```
