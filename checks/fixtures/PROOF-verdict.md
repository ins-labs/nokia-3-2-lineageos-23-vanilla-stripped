# PROOF: CHK-VERDICT

B13 is "verdict.json atomic every cycle, full schema; missing/stale/unparseable/absent field = FAIL"; C17 is "Missing/stale/unparseable verdict = FAIL halt; silence never health". The plan names the document and no writer, so the increment is both halves: `scripts/run-pass.sh` now writes `verdict.json` on every exit path, in a temporary file renamed into place, and `checks/check_verdict.py` decides it. Each case below is a lane directory holding a verdict and the pass's milestone clock, with one thing broken.

The writer has its own test, `tests/verdict-writer/test_verdict_writer.py`, which lifts `write_verdict` out of `run-pass.sh` and runs it on the records a pass leaves behind: 10/10 cases (PASS, FAIL with its reason, LOG_BRANCH_STALLED from the gate's hardstop, no temporary file left, and phases null rather than invented when nothing was recorded).

Run on 2026-12-22 with `bash checks/fixtures/proof_verdict.sh` on this tree; the output is the check's own, pasted whole.

```
--- pass-control
    verdict:  PASS rc=0 at 2026-12-22T09:11:40Z
    phases:   boot 693.2s, settle 1800.0s, pass 2493.2s; tier tcg, clock adb
    NOTE CHK-VERDICT atomicity is decided by its consequences - the document is whole and no temporary file was left - not by watching the rename
    PASS CHK-VERDICT one whole verdict document, full schema, fresh, and consistent with the pass that wrote it, at /tmp/lt/checks/fixtures/verdict/pass-control/verdict.json
    PROOF OK: exit 0 -
--- pass-failed
    verdict:  FAIL rc=1 at 2026-12-22T09:11:40Z
    phases:   boot 693.2s, settle 1800.0s, pass 2493.2s; tier tcg, clock adb
    NOTE CHK-VERDICT atomicity is decided by its consequences - the document is whole and no temporary file was left - not by watching the rename
    PASS CHK-VERDICT one whole verdict document, full schema, fresh, and consistent with the pass that wrote it, at /tmp/lt/checks/fixtures/verdict/pass-failed/verdict.json
    PROOF OK: exit 0 -
--- no-clocks
    verdict:  PASS rc=0 at 2026-12-22T09:11:40Z
    phases:   boot 693.2s, settle 1800.0s, pass 2493.2s; tier tcg, clock adb
    NOTE CHK-VERDICT phase-clocks.tsv is absent, so freshness is not decided: an absent clock is not evidence that the verdict is stale
    NOTE CHK-VERDICT atomicity is decided by its consequences - the document is whole and no temporary file was left - not by watching the rename
    PASS CHK-VERDICT one whole verdict document, full schema, fresh, and consistent with the pass that wrote it, at /tmp/lt/checks/fixtures/verdict/no-clocks/verdict.json
    PROOF OK: exit 0 -
--- missing
    FATAL CHK-VERDICT VERDICT-MISSING /tmp/lt/checks/fixtures/verdict/missing/verdict.json is missing: C17's silence is not health, and a lane with no verdict has said nothing
    PROOF OK: exit 2 VERDICT-MISSING
--- unparseable
    FATAL CHK-VERDICT VERDICT-UNPARSEABLE /tmp/lt/checks/fixtures/verdict/unparseable/verdict.json is not one JSON object: Expecting value: line 1 column 36 (char 35). A torn write is the shape of a document that was never renamed into place
    PROOF OK: exit 1 VERDICT-UNPARSEABLE
--- torn-tmp
    verdict:  PASS rc=0 at 2026-12-22T09:11:40Z
    phases:   boot 693.2s, settle 1800.0s, pass 2493.2s; tier tcg, clock adb
    NOTE CHK-VERDICT atomicity is decided by its consequences - the document is whole and no temporary file was left - not by watching the rename
    FATAL CHK-VERDICT VERDICT-NOT-ATOMIC verdict.json.tmp is still in the lane directory: the write never renamed into place, so the document in place is from an earlier write or from none
    CHK-VERDICT: the verdict document does not hold (VERDICT-NOT-ATOMIC)
    PROOF OK: exit 1 VERDICT-NOT-ATOMIC
--- schema-no-stamp
    verdict:  PASS rc=0 at None
    phases:   boot 693.2s, settle 1800.0s, pass 2493.2s; tier tcg, clock adb
    NOTE CHK-VERDICT atomicity is decided by its consequences - the document is whole and no temporary file was left - not by watching the rename
    FATAL CHK-VERDICT VERDICT-SCHEMA verdict.json has no `decided_at`: B13's full schema names every field, and a reader who has to guess one is reading a different document
    FATAL CHK-VERDICT VERDICT-SCHEMA verdict.json `decided_at` is None: C17 orders verdicts by time, so the stamp is second-precision UTC ending in Z
    CHK-VERDICT: the verdict document does not hold (VERDICT-SCHEMA)
    PROOF OK: exit 1 VERDICT-SCHEMA
--- schema-no-phases
    verdict:  PASS rc=0 at 2026-12-22T09:11:40Z
    phases:   boot Nones, settle Nones, pass Nones; tier tcg, clock adb
    NOTE CHK-VERDICT atomicity is decided by its consequences - the document is whole and no temporary file was left - not by watching the rename
    FATAL CHK-VERDICT VERDICT-SCHEMA verdict.json has no `phases`: B13's full schema names every field, and a reader who has to guess one is reading a different document
    FATAL CHK-VERDICT VERDICT-SCHEMA verdict.json `phases` is not an object: None
    CHK-VERDICT: the verdict document does not hold (VERDICT-SCHEMA)
    PROOF OK: exit 1 VERDICT-SCHEMA
--- unknown-value
    verdict:  OK rc=0 at 2026-12-22T09:11:40Z
    phases:   boot 693.2s, settle 1800.0s, pass 2493.2s; tier tcg, clock adb
    NOTE CHK-VERDICT atomicity is decided by its consequences - the document is whole and no temporary file was left - not by watching the rename
    FATAL CHK-VERDICT VERDICT-UNKNOWN-VALUE verdict.json says verdict='OK'; the plan's terminal values are PASS, FAIL, INFRA_FAIL, STALLED_PIPE, LOG_BRANCH_STALLED
    CHK-VERDICT: the verdict document does not hold (VERDICT-UNKNOWN-VALUE)
    PROOF OK: exit 1 VERDICT-UNKNOWN-VALUE
--- stale
    verdict:  PASS rc=0 at 2026-12-22T08:00:00Z
    phases:   boot 693.2s, settle 1800.0s, pass 2493.2s; tier tcg, clock adb
    NOTE CHK-VERDICT atomicity is decided by its consequences - the document is whole and no temporary file was left - not by watching the rename
    FATAL CHK-VERDICT VERDICT-STALE verdict.json was decided at 2026-12-22T08:00:00Z and phase-clocks.tsv records a boundary at 2026-12-22T09:11:33Z: the verdict was written before the pass ended, so it is a verdict about an earlier pass
    CHK-VERDICT: the verdict document does not hold (VERDICT-STALE)
    PROOF OK: exit 1 VERDICT-STALE
--- contradicts
    verdict:  PASS rc=1 at 2026-12-22T09:11:40Z
    phases:   boot 693.2s, settle 1800.0s, pass 2493.2s; tier tcg, clock adb
    NOTE CHK-VERDICT atomicity is decided by its consequences - the document is whole and no temporary file was left - not by watching the rename
    FATAL CHK-VERDICT VERDICT-CONTRADICTS-EXIT verdict.json says PASS and rc=1: a pass that did not exit 0 has not passed, and a document that says so is the silence C17 refuses
    CHK-VERDICT: the verdict document does not hold (VERDICT-CONTRADICTS-EXIT)
    PROOF OK: exit 1 VERDICT-CONTRADICTS-EXIT

11/11 cases behaved
```
