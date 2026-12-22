# PROOF: CHK-ANNOUNCE-EXEC

C6 is "Every action announced before execution, second-precision UTC+mono, exact command, expected effect". CHK-BYPASS-SCAN reads the same two records for a different question and says in its own docstring that it does not decide announce-before-start or the `exact_command` match; this is that half, on the same files. Each case breaks one thing in the announcement or in the execution it should have preceded.

Run on 2026-12-22 with `bash checks/fixtures/proof_announce_exec.sh` on this tree; the output is the check's own, pasted whole.

```
--- pass-clean
    announce: /tmp/tmp.3y8iEbljDp/pass-clean/announce.jsonl: 2 records, 2 ids
    snapshot: /tmp/tmp.3y8iEbljDp/pass-clean/snapshot.json: 2 processes carrying 1 action id(s)
    decided:  1 executed action(s) announced before they ran with the announced command
    NOTE CHK-ANNOUNCE-EXEC the execution times are the wrapper's own record: this check refuses an announcement with no execution time and an execution before its announcement, and cannot prove the wrapper stamped them honestly
    PASS CHK-ANNOUNCE-EXEC every executed action was announced before it ran, with the command it announced, at /tmp/tmp.3y8iEbljDp/pass-clean/announce.jsonl
    PROOF OK: exit 0 -
--- exec-not-recorded
    announce: /tmp/tmp.3y8iEbljDp/exec-not-recorded/announce.jsonl: 2 records, 2 ids
    snapshot: /tmp/tmp.3y8iEbljDp/exec-not-recorded/snapshot.json: 2 processes carrying 1 action id(s)
    decided:  1 executed action(s) announced before they ran with the announced command
    NOTE CHK-ANNOUNCE-EXEC the execution times are the wrapper's own record: this check refuses an announcement with no execution time and an execution before its announcement, and cannot prove the wrapper stamped them honestly
    FATAL CHK-ANNOUNCE-EXEC ANN-EXEC-NOT-RECORDED announce:1 A-0042 ran (the snapshot carries it) and the record holds no exec_utc/exec_mono: C6 is announce *before* execution, and a record with no execution time cannot show the order
    CHK-ANNOUNCE-EXEC: not every action was announced before it ran (ANN-EXEC-NOT-RECORDED)
    PROOF OK: exit 1 ANN-EXEC-NOT-RECORDED
--- exec-before-announce
    announce: /tmp/tmp.3y8iEbljDp/exec-before-announce/announce.jsonl: 2 records, 2 ids
    snapshot: /tmp/tmp.3y8iEbljDp/exec-before-announce/snapshot.json: 2 processes carrying 1 action id(s)
    decided:  1 executed action(s) announced before they ran with the announced command
    NOTE CHK-ANNOUNCE-EXEC the execution times are the wrapper's own record: this check refuses an announcement with no execution time and an execution before its announcement, and cannot prove the wrapper stamped them honestly
    FATAL CHK-ANNOUNCE-EXEC ANN-ORDER announce:1 A-0042 was executed at 2026-12-22T01:59:09Z and announced at 2026-12-22T01:59:11Z: the execution precedes the announcement on the UTC clock
    FATAL CHK-ANNOUNCE-EXEC ANN-ORDER announce:1 A-0042 exec_mono 123455.0 is before announce_mono 123456.789: the execution precedes the announcement on the mono clock
    CHK-ANNOUNCE-EXEC: not every action was announced before it ran (ANN-ORDER)
    PROOF OK: exit 1 ANN-ORDER
--- cmd-mismatch
    announce: /tmp/tmp.3y8iEbljDp/cmd-mismatch/announce.jsonl: 2 records, 2 ids
    snapshot: /tmp/tmp.3y8iEbljDp/cmd-mismatch/snapshot.json: 2 processes carrying 1 action id(s)
    decided:  1 executed action(s) announced before they ran with the announced command
    NOTE CHK-ANNOUNCE-EXEC the execution times are the wrapper's own record: this check refuses an announcement with no execution time and an execution before its announcement, and cannot prove the wrapper stamped them honestly
    FATAL CHK-ANNOUNCE-EXEC ANN-CMD-MISMATCH announce:1 A-0042 announced `adb -s emulator-5554 shell am start -n com.android.settings/.Settings`, and the processes carrying that id ran adb -s emulator-5554 shell am start -n com.android.settings/.SettingsActivity; adb -s emulator-5554 shell am start -n com.android.settings/.SettingsActivity: C6's announcement names the exact command, so a different command is a different action
    CHK-ANNOUNCE-EXEC: not every action was announced before it ran (ANN-CMD-MISMATCH)
    PROOF OK: exit 1 ANN-CMD-MISMATCH
--- duplicate-id
    announce: /tmp/tmp.3y8iEbljDp/duplicate-id/announce.jsonl: 3 records, 2 ids
    snapshot: /tmp/tmp.3y8iEbljDp/duplicate-id/snapshot.json: 2 processes carrying 1 action id(s)
    decided:  1 executed action(s) announced before they ran with the announced command
    NOTE CHK-ANNOUNCE-EXEC the execution times are the wrapper's own record: this check refuses an announcement with no execution time and an execution before its announcement, and cannot prove the wrapper stamped them honestly
    FATAL CHK-ANNOUNCE-EXEC ANN-ID-DUPLICATE announce:3 announces A-0042 again (first at announce:1): two announcements for one id cannot say which one the execution answered
    CHK-ANNOUNCE-EXEC: not every action was announced before it ran (ANN-ID-DUPLICATE)
    PROOF OK: exit 1 ANN-ID-DUPLICATE
--- fractional-utc
    announce: /tmp/tmp.3y8iEbljDp/fractional-utc/announce.jsonl: 2 records, 1 ids
    snapshot: /tmp/tmp.3y8iEbljDp/fractional-utc/snapshot.json: 2 processes carrying 1 action id(s)
    decided:  0 executed action(s) announced before they ran with the announced command
    NOTE CHK-ANNOUNCE-EXEC A-0042 ran without an announcement record; that is CHK-BYPASS-SCAN's finding, and this check does not repeat it
    NOTE CHK-ANNOUNCE-EXEC the execution times are the wrapper's own record: this check refuses an announcement with no execution time and an execution before its announcement, and cannot prove the wrapper stamped them honestly
    FATAL CHK-ANNOUNCE-EXEC ANN-TIME-PRECISION announce:1 `announce_utc` is '2026-12-22T01:59:11.412Z': C6 asks for second-precision UTC ending in Z, and a value that is not that cannot be ordered against another party's record
    CHK-ANNOUNCE-EXEC: not every action was announced before it ran (ANN-TIME-PRECISION)
    PROOF OK: exit 1 ANN-TIME-PRECISION
--- missing-effect
    announce: /tmp/tmp.3y8iEbljDp/missing-effect/announce.jsonl: 2 records, 1 ids
    snapshot: /tmp/tmp.3y8iEbljDp/missing-effect/snapshot.json: 2 processes carrying 1 action id(s)
    decided:  0 executed action(s) announced before they ran with the announced command
    NOTE CHK-ANNOUNCE-EXEC A-0042 ran without an announcement record; that is CHK-BYPASS-SCAN's finding, and this check does not repeat it
    NOTE CHK-ANNOUNCE-EXEC the execution times are the wrapper's own record: this check refuses an announcement with no execution time and an execution before its announcement, and cannot prove the wrapper stamped them honestly
    FATAL CHK-ANNOUNCE-EXEC ANN-SCHEMA announce:1 has no `expected_effect`: C6's announcement names the action, the clock, the exact command and the expected effect, and a record missing one of them does not say what was announced
    CHK-ANNOUNCE-EXEC: not every action was announced before it ran (ANN-SCHEMA)
    PROOF OK: exit 1 ANN-SCHEMA
--- no-snapshot
    FATAL CHK-ANNOUNCE-EXEC ANN-ARGS the snapshot carries no `procs` list: without the processes that ran there is nothing to compare an announcement with
    PROOF OK: exit 2 ANN-ARGS

8/8 cases behaved
```
