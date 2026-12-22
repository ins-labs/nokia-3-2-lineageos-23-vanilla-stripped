# CHK-LEDGER-ADMIT, made to refuse

Run on 2026-12-22T06:21:21Z with `bash checks/fixtures/proof_ledger_admit.sh` on this tree. Every case below
is a real lane directory under `checks/fixtures/ledger-admit/` holding a proposed ledger entry and
the ledger it would join; the output is the check's own, pasted whole.

The passing cases are there to show the check is not a blanket refusal: a well-formed variant that
changes exactly its named variable is admitted, and so is a control row, which the plan's own
`admit()` exempts from the one-key rule.

Two things about the fixture set that a reader should not have to work out:

- Every `config_sha` and `parent_sha` in these fixtures is now a real DEF-3 hash of the map it
  names. Before DEF-3 the fixtures used strings like `sha-control-0001`; with the binding in
  place a made-up string is itself a violation, so the fixtures would have been testing the
  binding instead of the thing each was built for.
- `diff-none` also reports `LEDGER-DUP-INFLIGHT`, and that is correct rather than a leak: a config
  identical to a ledger row's is the same map, so it is the same hash, so it is also a duplicate.
  One planted fault can be two true findings when the fault is "this is a clone".

The `DEF-3` cases at the end are one clause of the definition each: the hash, the parent's hash,
an excluded key, run identity under another key, a float, a variant whose key set is not its
parent's, and an empty map.

```
--- pass-variant
    NOTE CHK-LEDGER-ADMIT config_sha 2ca692eb609f... is the hash of the 109-byte map with 7 key(s): cores, gic-version, harness, kernel, mem, ramfb, sve
    PASS CHK-LEDGER-ADMIT admit gic3b/v3 variable=sve config_sha=2ca692eb609fba9a12aaa7f22c11e84712cb09ea7fa0494a7c8c77ebe7993957 (= sha256 of the 109-byte map with 7 key(s)) against 2 ledger row(s)
    PROOF OK: exit 0
--- pass-control
    NOTE CHK-LEDGER-ADMIT config_sha 6e1e358e2bd5... is the hash of the 108-byte map with 7 key(s): cores, gic-version, harness, kernel, mem, ramfb, sve
    NOTE CHK-LEDGER-ADMIT control row has no resolvable parent config (parent_sha sha-baseline); the plan exempts control from the diff rule, so it is admitted on the duplicate check alone
    PASS CHK-LEDGER-ADMIT admit control/c2 variable=control config_sha=6e1e358e2bd59573fef8775b4c745289f71813cdaf0866c09becbf9fdb03c1c0 (= sha256 of the 108-byte map with 7 key(s)) against 1 ledger row(s)
    PROOF OK: exit 0
--- dup-inflight
    NOTE CHK-LEDGER-ADMIT config_sha 2ca692eb609f... is the hash of the 109-byte map with 7 key(s): cores, gic-version, harness, kernel, mem, ramfb, sve
    FATAL CHK-LEDGER-ADMIT LEDGER-DUP-INFLIGHT config_sha 2ca692eb609fba9a12aaa7f22c11e84712cb09ea7fa0494a7c8c77ebe7993957 is already in flight as sveoff/v2 at ledger line 2 (verdict none); a second in-flight row with the same config hash is a clone lane
    CHK-LEDGER-ADMIT: refused (LEDGER-DUP-INFLIGHT)
    PROOF OK: exit 1 LEDGER-DUP-INFLIGHT
--- dup-existing
    NOTE CHK-LEDGER-ADMIT config_sha 52c246f5c0b3... is the hash of the 108-byte map with 7 key(s): cores, gic-version, harness, kernel, mem, ramfb, sve
    FATAL CHK-LEDGER-ADMIT LEDGER-DUP-EXISTING config_sha 52c246f5c0b3b855d1576db1deac6c67ec2b7d1c69cf01e92f329e7f3515b3a4 is already recorded by gic3/v1 at ledger line 2 (verdict PASS); a duplicate of an existing entry is refused, not appended
    CHK-LEDGER-ADMIT: refused (LEDGER-DUP-EXISTING)
    PROOF OK: exit 1 LEDGER-DUP-EXISTING
--- diff-multi
    NOTE CHK-LEDGER-ADMIT config_sha e8bc60a8169e... is the hash of the 109-byte map with 7 key(s): cores, gic-version, harness, kernel, mem, ramfb, sve
    FATAL CHK-LEDGER-ADMIT LEDGER-DIFF-MULTI config differs from parent 6e1e358e2bd59573fef8775b4c745289f71813cdaf0866c09becbf9fdb03c1c0 in 2 keys ['gic-version', 'sve']; exactly one named variable may differ
    CHK-LEDGER-ADMIT: refused (LEDGER-DIFF-MULTI)
    PROOF OK: exit 1 LEDGER-DIFF-MULTI
--- diff-none
    NOTE CHK-LEDGER-ADMIT config_sha 6e1e358e2bd5... is the hash of the 108-byte map with 7 key(s): cores, gic-version, harness, kernel, mem, ramfb, sve
    FATAL CHK-LEDGER-ADMIT LEDGER-DUP-INFLIGHT config_sha 6e1e358e2bd59573fef8775b4c745289f71813cdaf0866c09becbf9fdb03c1c0 is already in flight as control/c1 at ledger line 1 (verdict none); a second in-flight row with the same config hash is a clone lane
    FATAL CHK-LEDGER-ADMIT LEDGER-DIFF-NONE config is identical to parent 6e1e358e2bd59573fef8775b4c745289f71813cdaf0866c09becbf9fdb03c1c0 in every key; variable 'gic-version' changed nothing, so this row is a clone of its parent
    CHK-LEDGER-ADMIT: refused (LEDGER-DIFF-NONE, LEDGER-DUP-INFLIGHT)
    PROOF OK: exit 1 LEDGER-DIFF-NONE
--- diff-other
    NOTE CHK-LEDGER-ADMIT config_sha 2ca692eb609f... is the hash of the 109-byte map with 7 key(s): cores, gic-version, harness, kernel, mem, ramfb, sve
    FATAL CHK-LEDGER-ADMIT LEDGER-DIFF-OTHER config differs from parent 6e1e358e2bd59573fef8775b4c745289f71813cdaf0866c09becbf9fdb03c1c0 in 'sve', but the entry names 'gic-version' as its variable; the row is mislabelled
    CHK-LEDGER-ADMIT: refused (LEDGER-DIFF-OTHER)
    PROOF OK: exit 1 LEDGER-DIFF-OTHER
--- variable-unknown
    NOTE CHK-LEDGER-ADMIT config_sha 52c246f5c0b3... is the hash of the 108-byte map with 7 key(s): cores, gic-version, harness, kernel, mem, ramfb, sve
    FATAL CHK-LEDGER-ADMIT LEDGER-VARIABLE-UNKNOWN variable 'tb-size' is a key in neither the entry's config nor its parent's; config keys are cores, gic-version, harness, kernel, mem, ramfb, sve
    CHK-LEDGER-ADMIT: refused (LEDGER-VARIABLE-UNKNOWN)
    PROOF OK: exit 1 LEDGER-VARIABLE-UNKNOWN
--- parent-unknown
    NOTE CHK-LEDGER-ADMIT config_sha 52c246f5c0b3... is the hash of the 108-byte map with 7 key(s): cores, gic-version, harness, kernel, mem, ramfb, sve
    FATAL CHK-LEDGER-ADMIT LEDGER-PARENT-UNKNOWN variable 'gic-version' is a variant, but its parent config cannot be resolved: parent_sha sha-does-not-exist matches no ledger entry, no `parent` mapping and no parent.json. A variant whose parent is unseen cannot be shown to change one key
    CHK-LEDGER-ADMIT: refused (LEDGER-PARENT-UNKNOWN)
    PROOF OK: exit 1 LEDGER-PARENT-UNKNOWN
--- schema-missing
    NOTE CHK-LEDGER-ADMIT config_sha 52c246f5c0b3... is the hash of the 108-byte map with 7 key(s): cores, gic-version, harness, kernel, mem, ramfb, sve
    FATAL CHK-LEDGER-ADMIT LEDGER-SCHEMA entry has no `run_id`; the plan's row is ts, lane, run_id, config_sha, variable, parent_sha, commit_sha, artifact_sha256, verdict, owner
    CHK-LEDGER-ADMIT: refused (LEDGER-SCHEMA)
    PROOF OK: exit 1 LEDGER-SCHEMA
--- bad-artifact-hash
    NOTE CHK-LEDGER-ADMIT config_sha 52c246f5c0b3... is the hash of the 108-byte map with 7 key(s): cores, gic-version, harness, kernel, mem, ramfb, sve
    FATAL CHK-LEDGER-ADMIT LEDGER-SCHEMA artifact_sha256[0] is not a full lowercase sha256: 'not-a-hash'
    CHK-LEDGER-ADMIT: refused (LEDGER-SCHEMA)
    PROOF OK: exit 1 LEDGER-SCHEMA
--- config-conflict
    NOTE CHK-LEDGER-ADMIT config_sha 52c246f5c0b3... is the hash of the 108-byte map with 7 key(s): cores, gic-version, harness, kernel, mem, ramfb, sve
    FATAL CHK-LEDGER-ADMIT LEDGER-CONFIG-CONFLICT the entry carries a `config` mapping and the lane recorded config.json; they differ in ['gic-version', 'mem']. One of the two is not the config this row was admitted on
    CHK-LEDGER-ADMIT: refused (LEDGER-CONFIG-CONFLICT)
    PROOF OK: exit 1 LEDGER-CONFIG-CONFLICT
--- no-config
    FATAL CHK-LEDGER-ADMIT LEDGER-NO-CONFIG the entry carries no `config` mapping and the lane recorded no config.json; the diff the rule is about cannot be computed
    CHK-LEDGER-ADMIT: refused (LEDGER-NO-CONFIG)
    PROOF OK: exit 1 LEDGER-NO-CONFIG
--- config-sha-wrong
    FATAL CHK-LEDGER-ADMIT LEDGER-CONFIG-SHA config_sha 45fc834635535d1e8d5dd6e1c8f872fc47d7b2c0af0433987c06d80d185de4fc is not the hash of the config map this row is admitted on. DEF-3: sha256 over canonical JSON (sorted keys, separators ',' and ':', UTF-8, no trailing newline) of the 109-byte map with keys cores, gic-version, harness, kernel, mem, ramfb, sve is 2ca692eb609fba9a12aaa7f22c11e84712cb09ea7fa0494a7c8c77ebe7993957.
    CHK-LEDGER-ADMIT: refused (LEDGER-CONFIG-SHA)
    PROOF OK: exit 1 LEDGER-CONFIG-SHA
--- parent-sha-wrong
    NOTE CHK-LEDGER-ADMIT config_sha c44177b33db3... is the hash of the 111-byte map with 7 key(s): cores, gic-version, harness, kernel, mem, ramfb, sve
    FATAL CHK-LEDGER-ADMIT LEDGER-PARENT-SHA parent_sha 6e1e358e2bd59573fef8775b4c745289f71813cdaf0866c09becbf9fdb03c1c0 is not the hash of the parent config map it resolves to: DEF-3's hash of that 111-byte map is e80afbe313ed4097d5123bdb8f724f6cea8b5aa1f51e9e0a21f95019220e689e. The diff is then computed against a map the entry does not name.
    CHK-LEDGER-ADMIT: refused (LEDGER-PARENT-SHA)
    PROOF OK: exit 1 LEDGER-PARENT-SHA
--- config-excluded-key
    NOTE CHK-LEDGER-ADMIT config_sha ce209bec764a... is the hash of the 125-byte map with 8 key(s): cores, gic-version, harness, kernel, mem, ramfb, run_id, sve
    NOTE CHK-LEDGER-ADMIT control row has no resolvable parent config (parent_sha sha-baseline); the plan exempts control from the diff rule, so it is admitted on the duplicate check alone
    FATAL CHK-LEDGER-ADMIT LEDGER-CONFIG-EXCLUDED-KEY the config map carries run_id, which DEF-3 excludes: the map holds what the dispatch fixes, never a ledger column or anything about the run. A hash over run identity makes every run unique and the duplicate rule dead
    CHK-LEDGER-ADMIT: refused (LEDGER-CONFIG-EXCLUDED-KEY)
    PROOF OK: exit 1 LEDGER-CONFIG-EXCLUDED-KEY
--- config-run-identity
    NOTE CHK-LEDGER-ADMIT config_sha 7703172d1487... is the hash of the 120-byte map with 8 key(s): cores, gic-version, harness, kernel, mem, note, ramfb, sve
    NOTE CHK-LEDGER-ADMIT control row has no resolvable parent config (parent_sha sha-baseline); the plan exempts control from the diff rule, so it is admitted on the duplicate check alone
    FATAL CHK-LEDGER-ADMIT LEDGER-CONFIG-RUN-IDENTITY the config map reproduces this row's own run identity in note=c3; DEF-3 excludes run identity under any key name, because a map that differs per run cannot be a duplicate key
    CHK-LEDGER-ADMIT: refused (LEDGER-CONFIG-RUN-IDENTITY)
    PROOF OK: exit 1 LEDGER-CONFIG-RUN-IDENTITY
--- config-float
    NOTE CHK-LEDGER-ADMIT config_sha b004f8f6695b... is the hash of the 110-byte map with 7 key(s): cores, gic-version, harness, kernel, mem, ramfb, sve
    NOTE CHK-LEDGER-ADMIT control row has no resolvable parent config (parent_sha sha-baseline); the plan exempts control from the diff rule, so it is admitted on the duplicate check alone
    FATAL CHK-LEDGER-ADMIT LEDGER-CONFIG-TYPE mem is a float; DEF-3 says integers are JSON integers, booleans are true/false and no value is a float, so two lanes cannot disagree on the same config's hash
    CHK-LEDGER-ADMIT: refused (LEDGER-CONFIG-TYPE)
    PROOF OK: exit 1 LEDGER-CONFIG-TYPE
--- keyset-variant
    NOTE CHK-LEDGER-ADMIT config_sha 8b55ab73fa7b... is the hash of the 123-byte map with 8 key(s): cores, gic-version, harness, kernel, mem, ramfb, sve, tb-size
    FATAL CHK-LEDGER-ADMIT LEDGER-KEYSET the variant's config map and its parent 6e1e358e2bd59573fef8775b4c745289f71813cdaf0866c09becbf9fdb03c1c0 do not carry the same keys; only in the variant: tb-size; only in the parent: none. DEF-3: a variant carries the same key set as its parent, so the one variable is a change of value and not of shape
    CHK-LEDGER-ADMIT: refused (LEDGER-KEYSET)
    PROOF OK: exit 1 LEDGER-KEYSET
--- empty-config
    NOTE CHK-LEDGER-ADMIT control row has no resolvable parent config (parent_sha sha-baseline); the plan exempts control from the diff rule, so it is admitted on the duplicate check alone
    FATAL CHK-LEDGER-ADMIT LEDGER-NO-CONFIG the config map is empty; DEF-3 hashes what the dispatch fixes, and an empty map commits to nothing while still producing a hash
    CHK-LEDGER-ADMIT: refused (LEDGER-NO-CONFIG)
    PROOF OK: exit 1 LEDGER-NO-CONFIG
--- tmp.7EB3nF0Z1u
    FATAL CHK-LEDGER-ADMIT LEDGER-MISSING no ledger at /tmp/tmp.7EB3nF0Z1u/ledger.jsonl; there is nothing to admit a row against
    CHK-LEDGER-ADMIT: refused (LEDGER-MISSING)
    PROOF OK: exit 2 LEDGER-MISSING

21/21 cases behaved
```
