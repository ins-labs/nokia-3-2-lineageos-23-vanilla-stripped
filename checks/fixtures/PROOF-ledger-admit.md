# CHK-LEDGER-ADMIT, made to refuse

Run on 2026-12-22T06:06:11Z with `bash checks/fixtures/proof_ledger_admit.sh` on this
tree. Every case below is a real lane directory under `checks/fixtures/ledger-admit/` holding a
proposed ledger entry and the ledger it would join; the output is the check's own, pasted whole.

The passing cases are there to show the check is not a blanket refusal: a well-formed variant that
changes exactly its named variable is admitted, and so is a control row, which the plan's own
`admit()` exempts from the one-key rule.

```
--- pass-variant
    PASS CHK-LEDGER-ADMIT admit gic3b/v3 variable=gic-version config_sha=sha-variant-0002 against 2 ledger row(s)
    PROOF OK: exit 0
--- pass-control
    NOTE CHK-LEDGER-ADMIT control row has no resolvable parent config (parent_sha sha-baseline); the plan exempts control from the diff rule, so it is admitted on the duplicate check alone
    PASS CHK-LEDGER-ADMIT admit control/c2 variable=control config_sha=sha-control-0002 against 1 ledger row(s)
    PROOF OK: exit 0
--- dup-inflight
    FATAL CHK-LEDGER-ADMIT LEDGER-DUP-INFLIGHT config_sha sha-inflight-0001 is already in flight as sveoff/v2 at ledger line 2 (verdict none); a second in-flight row with the same config hash is a clone lane
    CHK-LEDGER-ADMIT: refused (LEDGER-DUP-INFLIGHT)
    PROOF OK: exit 1 LEDGER-DUP-INFLIGHT
--- dup-existing
    FATAL CHK-LEDGER-ADMIT LEDGER-DUP-EXISTING config_sha sha-variant-0001 is already recorded by gic3/v1 at ledger line 2 (verdict PASS); a duplicate of an existing entry is refused, not appended
    CHK-LEDGER-ADMIT: refused (LEDGER-DUP-EXISTING)
    PROOF OK: exit 1 LEDGER-DUP-EXISTING
--- diff-multi
    FATAL CHK-LEDGER-ADMIT LEDGER-DIFF-MULTI config differs from parent sha-control-0001 in 2 keys ['gic-version', 'sve']; exactly one named variable may differ
    CHK-LEDGER-ADMIT: refused (LEDGER-DIFF-MULTI)
    PROOF OK: exit 1 LEDGER-DIFF-MULTI
--- diff-none
    FATAL CHK-LEDGER-ADMIT LEDGER-DIFF-NONE config is identical to parent sha-control-0001 in every key; variable 'gic-version' changed nothing, so this row is a clone of its parent
    CHK-LEDGER-ADMIT: refused (LEDGER-DIFF-NONE)
    PROOF OK: exit 1 LEDGER-DIFF-NONE
--- diff-other
    FATAL CHK-LEDGER-ADMIT LEDGER-DIFF-OTHER config differs from parent sha-control-0001 in 'sve', but the entry names 'gic-version' as its variable; the row is mislabelled
    CHK-LEDGER-ADMIT: refused (LEDGER-DIFF-OTHER)
    PROOF OK: exit 1 LEDGER-DIFF-OTHER
--- variable-unknown
    FATAL CHK-LEDGER-ADMIT LEDGER-VARIABLE-UNKNOWN variable 'tb-size' is a key in neither the entry's config nor its parent's; config keys are cores, gic-version, harness, kernel, mem, ramfb, sve
    CHK-LEDGER-ADMIT: refused (LEDGER-VARIABLE-UNKNOWN)
    PROOF OK: exit 1 LEDGER-VARIABLE-UNKNOWN
--- parent-unknown
    FATAL CHK-LEDGER-ADMIT LEDGER-PARENT-UNKNOWN variable 'gic-version' is a variant, but its parent config cannot be resolved: parent_sha sha-does-not-exist matches no ledger entry, no `parent` mapping and no parent.json. A variant whose parent is unseen cannot be shown to change one key
    CHK-LEDGER-ADMIT: refused (LEDGER-PARENT-UNKNOWN)
    PROOF OK: exit 1 LEDGER-PARENT-UNKNOWN
--- schema-missing
    FATAL CHK-LEDGER-ADMIT LEDGER-SCHEMA entry has no `run_id`; the plan's row is ts, lane, run_id, config_sha, variable, parent_sha, commit_sha, artifact_sha256, verdict, owner
    CHK-LEDGER-ADMIT: refused (LEDGER-SCHEMA)
    PROOF OK: exit 1 LEDGER-SCHEMA
--- bad-artifact-hash
    FATAL CHK-LEDGER-ADMIT LEDGER-SCHEMA artifact_sha256[0] is not a full lowercase sha256: 'deadbeef'
    CHK-LEDGER-ADMIT: refused (LEDGER-SCHEMA)
    PROOF OK: exit 1 LEDGER-SCHEMA
--- config-conflict
    FATAL CHK-LEDGER-ADMIT LEDGER-CONFIG-CONFLICT the entry carries a `config` mapping and the lane recorded config.json; they differ in ['mem']. One of the two is not the config this row was admitted on
    CHK-LEDGER-ADMIT: refused (LEDGER-CONFIG-CONFLICT)
    PROOF OK: exit 1 LEDGER-CONFIG-CONFLICT
--- no-config
    FATAL CHK-LEDGER-ADMIT LEDGER-NO-CONFIG the entry carries no `config` mapping and the lane recorded no config.json; the diff the rule is about cannot be computed
    CHK-LEDGER-ADMIT: refused (LEDGER-NO-CONFIG)
    PROOF OK: exit 1 LEDGER-NO-CONFIG
--- tmp.O2yXO6oaXM
    FATAL CHK-LEDGER-ADMIT LEDGER-MISSING no ledger at /tmp/tmp.O2yXO6oaXM/ledger.jsonl; there is nothing to admit a row against
    CHK-LEDGER-ADMIT: refused (LEDGER-MISSING)
    PROOF OK: exit 2 LEDGER-MISSING

14/14 cases behaved
```
