# CHK-LEDGER-ADMIT, made to refuse

Run on 2026-12-22T07:12Z with `bash checks/fixtures/proof_ledger_admit.sh` on this tree (head
`091f8f17` plus this change). Every case below is a real lane directory under
`checks/fixtures/ledger-admit/` holding a proposed ledger entry, the ledger it would join and,
since the dispatch binding, the lane's own QEMU argv record; the output is the check's own,
pasted whole.

The passing cases are there to show the check is not a blanket refusal: a well-formed control row
is admitted, and so is a variant that changes exactly its named variable - both against the argv
the lane ran, not against the row's own word.

Four things about the fixture set that a reader should not have to work out:

- Every `config_sha` and `parent_sha` is a real DEF-3 hash of the map it names, and every map is
  DEF-3's own key vocabulary: `qemu.machine`, `qemu.cpu`, `qemu.smp`, `qemu.mem_mb`,
  `qemu.accel`, `qemu.devices`, `qemu.hostfwd`, `qemu.vnc`. The keys the older fixtures used
  (`cores`, `mem`, `ramfb`, `sve`, `harness`) are not DEF-3 names and are now refused, which is
  the point of the closed vocabulary.
- Every case that is not about the dispatch record carries a `qemu-cmdline.txt` in the shape
  `scripts/vm.sh` writes: one argument per line, then a `joined:` line. `pass-control` carries it
  under `out-control/`, which is where the pass puts it.
- `diff-none` also reports `LEDGER-DUP-INFLIGHT`, and that is correct rather than a leak: a config
  identical to a ledger row's is the same map, so it is the same hash, so it is also a duplicate.
  One planted fault can be two true findings when the fault is "this is a clone". Every other
  case is one fault and one finding.
- The canonical-form case at the end is not a lane directory. It compares the check's hash with
  DEF-3's own `json.dumps` call on a map holding a non-ASCII value, because `ensure_ascii=True`
  (the definition) and `ensure_ascii=False` hash that value to two different strings, and the
  check has to be the definition.

```
--- pass-variant
    NOTE CHK-LEDGER-ADMIT config_sha 45f310c92b63... is the hash of the 643-byte map with 8 key(s): qemu.accel, qemu.cpu, qemu.devices, qemu.hostfwd, qemu.machine, qemu.mem_mb, qemu.smp, qemu.vnc
    PASS CHK-LEDGER-ADMIT admit smp3/v3 variable=qemu.smp config_sha=45f310c92b630077e992d1e725831d4f766686c74cae31cc1549ca026172e280 (= sha256 of the 643-byte map with 8 key(s)) against 1 ledger row(s)
    NOTE CHK-LEDGER-ADMIT every key the map carries under QEMU is the value in /workspace/repo/checks/fixtures/ledger-admit/pass-variant/qemu-cmdline.txt (qemu.accel, qemu.cpu, qemu.devices, qemu.hostfwd, qemu.machine, qemu.mem_mb, qemu.smp, qemu.vnc)
    PROOF OK: exit 0
--- pass-control
    NOTE CHK-LEDGER-ADMIT config_sha 543fade7faed... is the hash of the 643-byte map with 8 key(s): qemu.accel, qemu.cpu, qemu.devices, qemu.hostfwd, qemu.machine, qemu.mem_mb, qemu.smp, qemu.vnc
    NOTE CHK-LEDGER-ADMIT control row has no resolvable parent config (parent_sha sha-baseline); the plan exempts control from the diff rule, so it is admitted on the duplicate check alone
    PASS CHK-LEDGER-ADMIT admit control/c2 variable=control config_sha=543fade7faed55cfcbb05b7b5da83dcf6f002723721ee474d6035c196d1a720a (= sha256 of the 643-byte map with 8 key(s)) against 1 ledger row(s)
    NOTE CHK-LEDGER-ADMIT every key the map carries under QEMU is the value in /workspace/repo/checks/fixtures/ledger-admit/pass-control/out-control/qemu-cmdline.txt (qemu.accel, qemu.cpu, qemu.devices, qemu.hostfwd, qemu.machine, qemu.mem_mb, qemu.smp, qemu.vnc)
    PROOF OK: exit 0
--- dup-inflight
    NOTE CHK-LEDGER-ADMIT config_sha 45f310c92b63... is the hash of the 643-byte map with 8 key(s): qemu.accel, qemu.cpu, qemu.devices, qemu.hostfwd, qemu.machine, qemu.mem_mb, qemu.smp, qemu.vnc
    FATAL CHK-LEDGER-ADMIT LEDGER-DUP-INFLIGHT config_sha 45f310c92b630077e992d1e725831d4f766686c74cae31cc1549ca026172e280 is already in flight as smp3/v2 at ledger line 2 (verdict none); a second in-flight row with the same config hash is a clone lane
    CHK-LEDGER-ADMIT: refused (LEDGER-DUP-INFLIGHT)
    PROOF OK: exit 1 LEDGER-DUP-INFLIGHT
--- dup-existing
    NOTE CHK-LEDGER-ADMIT config_sha 45f310c92b63... is the hash of the 643-byte map with 8 key(s): qemu.accel, qemu.cpu, qemu.devices, qemu.hostfwd, qemu.machine, qemu.mem_mb, qemu.smp, qemu.vnc
    FATAL CHK-LEDGER-ADMIT LEDGER-DUP-EXISTING config_sha 45f310c92b630077e992d1e725831d4f766686c74cae31cc1549ca026172e280 is already recorded by smp3/v2 at ledger line 2 (verdict PASS); a duplicate of an existing entry is refused, not appended
    CHK-LEDGER-ADMIT: refused (LEDGER-DUP-EXISTING)
    PROOF OK: exit 1 LEDGER-DUP-EXISTING
--- diff-multi
    NOTE CHK-LEDGER-ADMIT config_sha 058bf26ed619... is the hash of the 644-byte map with 8 key(s): qemu.accel, qemu.cpu, qemu.devices, qemu.hostfwd, qemu.machine, qemu.mem_mb, qemu.smp, qemu.vnc
    FATAL CHK-LEDGER-ADMIT LEDGER-DIFF-MULTI config differs from parent 543fade7faed55cfcbb05b7b5da83dcf6f002723721ee474d6035c196d1a720a in 2 keys ['qemu.mem_mb', 'qemu.smp']; exactly one named variable may differ
    CHK-LEDGER-ADMIT: refused (LEDGER-DIFF-MULTI)
    PROOF OK: exit 1 LEDGER-DIFF-MULTI
--- diff-none
    NOTE CHK-LEDGER-ADMIT config_sha 543fade7faed... is the hash of the 643-byte map with 8 key(s): qemu.accel, qemu.cpu, qemu.devices, qemu.hostfwd, qemu.machine, qemu.mem_mb, qemu.smp, qemu.vnc
    FATAL CHK-LEDGER-ADMIT LEDGER-DUP-INFLIGHT config_sha 543fade7faed55cfcbb05b7b5da83dcf6f002723721ee474d6035c196d1a720a is already in flight as control/c1 at ledger line 1 (verdict none); a second in-flight row with the same config hash is a clone lane
    FATAL CHK-LEDGER-ADMIT LEDGER-DIFF-NONE config is identical to parent 543fade7faed55cfcbb05b7b5da83dcf6f002723721ee474d6035c196d1a720a in every key; variable 'qemu.smp' changed nothing, so this row is a clone of its parent
    CHK-LEDGER-ADMIT: refused (LEDGER-DIFF-NONE, LEDGER-DUP-INFLIGHT)
    PROOF OK: exit 1 LEDGER-DIFF-NONE
--- diff-other
    NOTE CHK-LEDGER-ADMIT config_sha 0ec5f378134a... is the hash of the 644-byte map with 8 key(s): qemu.accel, qemu.cpu, qemu.devices, qemu.hostfwd, qemu.machine, qemu.mem_mb, qemu.smp, qemu.vnc
    FATAL CHK-LEDGER-ADMIT LEDGER-DIFF-OTHER config differs from parent 543fade7faed55cfcbb05b7b5da83dcf6f002723721ee474d6035c196d1a720a in 'qemu.mem_mb', but the entry names 'qemu.smp' as its variable; the row is mislabelled
    CHK-LEDGER-ADMIT: refused (LEDGER-DIFF-OTHER)
    PROOF OK: exit 1 LEDGER-DIFF-OTHER
--- variable-unknown
    NOTE CHK-LEDGER-ADMIT config_sha 45f310c92b63... is the hash of the 643-byte map with 8 key(s): qemu.accel, qemu.cpu, qemu.devices, qemu.hostfwd, qemu.machine, qemu.mem_mb, qemu.smp, qemu.vnc
    FATAL CHK-LEDGER-ADMIT LEDGER-VARIABLE-UNKNOWN variable 'qemu.tb_size' is a key in neither the entry's config nor its parent's; config keys are qemu.accel, qemu.cpu, qemu.devices, qemu.hostfwd, qemu.machine, qemu.mem_mb, qemu.smp, qemu.vnc
    CHK-LEDGER-ADMIT: refused (LEDGER-VARIABLE-UNKNOWN)
    PROOF OK: exit 1 LEDGER-VARIABLE-UNKNOWN
--- parent-unknown
    NOTE CHK-LEDGER-ADMIT config_sha 45f310c92b63... is the hash of the 643-byte map with 8 key(s): qemu.accel, qemu.cpu, qemu.devices, qemu.hostfwd, qemu.machine, qemu.mem_mb, qemu.smp, qemu.vnc
    FATAL CHK-LEDGER-ADMIT LEDGER-PARENT-UNKNOWN variable 'qemu.smp' is a variant, but its parent config cannot be resolved: parent_sha 0ec5f378134a985161df54262985016ac46ecc2b84006fab5fd08c4e05cb4c1b matches no ledger entry, no `parent` mapping and no parent.json. A variant whose parent is unseen cannot be shown to change one key
    CHK-LEDGER-ADMIT: refused (LEDGER-PARENT-UNKNOWN)
    PROOF OK: exit 1 LEDGER-PARENT-UNKNOWN
--- schema-missing
    NOTE CHK-LEDGER-ADMIT config_sha 543fade7faed... is the hash of the 643-byte map with 8 key(s): qemu.accel, qemu.cpu, qemu.devices, qemu.hostfwd, qemu.machine, qemu.mem_mb, qemu.smp, qemu.vnc
    NOTE CHK-LEDGER-ADMIT control row has no resolvable parent config (parent_sha sha-baseline); the plan exempts control from the diff rule, so it is admitted on the duplicate check alone
    FATAL CHK-LEDGER-ADMIT LEDGER-SCHEMA entry has no `owner`; the plan's row is ts, lane, run_id, config_sha, variable, parent_sha, commit_sha, artifact_sha256, verdict, owner
    CHK-LEDGER-ADMIT: refused (LEDGER-SCHEMA)
    PROOF OK: exit 1 LEDGER-SCHEMA
--- bad-artifact-hash
    NOTE CHK-LEDGER-ADMIT config_sha 543fade7faed... is the hash of the 643-byte map with 8 key(s): qemu.accel, qemu.cpu, qemu.devices, qemu.hostfwd, qemu.machine, qemu.mem_mb, qemu.smp, qemu.vnc
    NOTE CHK-LEDGER-ADMIT control row has no resolvable parent config (parent_sha sha-baseline); the plan exempts control from the diff rule, so it is admitted on the duplicate check alone
    FATAL CHK-LEDGER-ADMIT LEDGER-SCHEMA artifact_sha256[0] is not a full lowercase sha256: 'not-a-sha'
    CHK-LEDGER-ADMIT: refused (LEDGER-SCHEMA)
    PROOF OK: exit 1 LEDGER-SCHEMA
--- config-conflict
    NOTE CHK-LEDGER-ADMIT config_sha 543fade7faed... is the hash of the 643-byte map with 8 key(s): qemu.accel, qemu.cpu, qemu.devices, qemu.hostfwd, qemu.machine, qemu.mem_mb, qemu.smp, qemu.vnc
    NOTE CHK-LEDGER-ADMIT control row has no resolvable parent config (parent_sha sha-baseline); the plan exempts control from the diff rule, so it is admitted on the duplicate check alone
    FATAL CHK-LEDGER-ADMIT LEDGER-CONFIG-CONFLICT the entry carries a `config` mapping and the lane recorded config.json; they differ in ['qemu.smp']. One of the two is not the config this row was admitted on
    CHK-LEDGER-ADMIT: refused (LEDGER-CONFIG-CONFLICT)
    PROOF OK: exit 1 LEDGER-CONFIG-CONFLICT
--- no-config
    FATAL CHK-LEDGER-ADMIT LEDGER-NO-CONFIG the entry carries no `config` mapping and the lane recorded no config.json; the diff the rule is about cannot be computed
    CHK-LEDGER-ADMIT: refused (LEDGER-NO-CONFIG)
    PROOF OK: exit 1 LEDGER-NO-CONFIG
--- config-sha-wrong
    NOTE CHK-LEDGER-ADMIT control row has no resolvable parent config (parent_sha sha-baseline); the plan exempts control from the diff rule, so it is admitted on the duplicate check alone
    FATAL CHK-LEDGER-ADMIT LEDGER-CONFIG-SHA config_sha 45fc834635535d1e8d5dd6e1c8f872fc47d7b2c0af0433987c06d80d185de4fc is not the hash of the config map this row is admitted on. DEF-3: sha256 over canonical JSON (sorted keys, separators ',' and ':', UTF-8, no trailing newline) of the 643-byte map with keys qemu.accel, qemu.cpu, qemu.devices, qemu.hostfwd, qemu.machine, qemu.mem_mb, qemu.smp, qemu.vnc is 543fade7faed55cfcbb05b7b5da83dcf6f002723721ee474d6035c196d1a720a.
    CHK-LEDGER-ADMIT: refused (LEDGER-CONFIG-SHA)
    PROOF OK: exit 1 LEDGER-CONFIG-SHA
--- parent-sha-wrong
    NOTE CHK-LEDGER-ADMIT config_sha 0ec5f378134a... is the hash of the 644-byte map with 8 key(s): qemu.accel, qemu.cpu, qemu.devices, qemu.hostfwd, qemu.machine, qemu.mem_mb, qemu.smp, qemu.vnc
    FATAL CHK-LEDGER-ADMIT LEDGER-PARENT-SHA parent_sha 45f310c92b630077e992d1e725831d4f766686c74cae31cc1549ca026172e280 is not the hash of the parent config map it resolves to: DEF-3's hash of that 643-byte map is 543fade7faed55cfcbb05b7b5da83dcf6f002723721ee474d6035c196d1a720a. The diff is then computed against a map the entry does not name.
    CHK-LEDGER-ADMIT: refused (LEDGER-PARENT-SHA)
    PROOF OK: exit 1 LEDGER-PARENT-SHA
--- config-excluded-key
    NOTE CHK-LEDGER-ADMIT config_sha df680dcde912... is the hash of the 660-byte map with 9 key(s): qemu.accel, qemu.cpu, qemu.devices, qemu.hostfwd, qemu.machine, qemu.mem_mb, qemu.smp, qemu.vnc, run_id
    NOTE CHK-LEDGER-ADMIT control row has no resolvable parent config (parent_sha sha-baseline); the plan exempts control from the diff rule, so it is admitted on the duplicate check alone
    FATAL CHK-LEDGER-ADMIT LEDGER-CONFIG-EXCLUDED-KEY the config map carries run_id, which DEF-3 excludes: the map holds what the dispatch fixes, never a ledger column or anything about the run. A hash over run identity makes every run unique and the duplicate rule dead
    CHK-LEDGER-ADMIT: refused (LEDGER-CONFIG-EXCLUDED-KEY)
    PROOF OK: exit 1 LEDGER-CONFIG-EXCLUDED-KEY
--- config-run-identity
    NOTE CHK-LEDGER-ADMIT config_sha 543fade7faed... is the hash of the 643-byte map with 8 key(s): qemu.accel, qemu.cpu, qemu.devices, qemu.hostfwd, qemu.machine, qemu.mem_mb, qemu.smp, qemu.vnc
    NOTE CHK-LEDGER-ADMIT control row has no resolvable parent config (parent_sha sha-baseline); the plan exempts control from the diff rule, so it is admitted on the duplicate check alone
    FATAL CHK-LEDGER-ADMIT LEDGER-CONFIG-RUN-IDENTITY the config map reproduces this row's own run identity in qemu.machine=virt; DEF-3 excludes run identity under any key name, because a map that differs per run cannot be a duplicate key
    CHK-LEDGER-ADMIT: refused (LEDGER-CONFIG-RUN-IDENTITY)
    PROOF OK: exit 1 LEDGER-CONFIG-RUN-IDENTITY
--- config-float
    NOTE CHK-LEDGER-ADMIT config_sha e423f3450b5e... is the hash of the 645-byte map with 8 key(s): qemu.accel, qemu.cpu, qemu.devices, qemu.hostfwd, qemu.machine, qemu.mem_mb, qemu.smp, qemu.vnc
    NOTE CHK-LEDGER-ADMIT control row has no resolvable parent config (parent_sha sha-baseline); the plan exempts control from the diff rule, so it is admitted on the duplicate check alone
    FATAL CHK-LEDGER-ADMIT LEDGER-CONFIG-TYPE qemu.mem_mb is a float; DEF-3 says integers are JSON integers, booleans are true/false and no value is a float, so two lanes cannot disagree on the same config's hash
    FATAL CHK-LEDGER-ADMIT LEDGER-CONFIG-TYPE qemu.mem_mb is float, want a JSON integer; DEF-3: integers as JSON integers, `8192` and not `"8192"`
    CHK-LEDGER-ADMIT: refused (LEDGER-CONFIG-TYPE)
    PROOF OK: exit 1 LEDGER-CONFIG-TYPE
--- keyset-variant
    NOTE CHK-LEDGER-ADMIT config_sha 543fade7faed... is the hash of the 643-byte map with 8 key(s): qemu.accel, qemu.cpu, qemu.devices, qemu.hostfwd, qemu.machine, qemu.mem_mb, qemu.smp, qemu.vnc
    FATAL CHK-LEDGER-ADMIT LEDGER-KEYSET the variant's config map and its parent b3bc4b12af53e615e5dc61f56d60baa4743fea864b3ba383d7cf7c6693d4d0d2 do not carry the same keys; only in the variant: qemu.vnc; only in the parent: none. DEF-3: a variant carries the same key set as its parent, so the one variable is a change of value and not of shape
    CHK-LEDGER-ADMIT: refused (LEDGER-KEYSET)
    PROOF OK: exit 1 LEDGER-KEYSET
--- empty-config
    NOTE CHK-LEDGER-ADMIT control row has no resolvable parent config (parent_sha sha-baseline); the plan exempts control from the diff rule, so it is admitted on the duplicate check alone
    FATAL CHK-LEDGER-ADMIT LEDGER-NO-CONFIG the config map is empty; DEF-3 hashes what the dispatch fixes, and an empty map commits to nothing while still producing a hash
    CHK-LEDGER-ADMIT: refused (LEDGER-NO-CONFIG)
    PROOF OK: exit 1 LEDGER-NO-CONFIG
--- config-key-unknown
    NOTE CHK-LEDGER-ADMIT config_sha f00ef847208c... is the hash of the 654-byte map with 9 key(s): mem, qemu.accel, qemu.cpu, qemu.devices, qemu.hostfwd, qemu.machine, qemu.mem_mb, qemu.smp, qemu.vnc
    NOTE CHK-LEDGER-ADMIT control row has no resolvable parent config (parent_sha sha-baseline); the plan exempts control from the diff rule, so it is admitted on the duplicate check alone
    FATAL CHK-LEDGER-ADMIT LEDGER-CONFIG-KEY-UNKNOWN the config map carries 'mem', which is not a dotted lower-case path; DEF-3 names every key by its dotted lower-case path (`qemu.mem_mb`, `guest.prop.ro.vndk.version`)
    CHK-LEDGER-ADMIT: refused (LEDGER-CONFIG-KEY-UNKNOWN)
    PROOF OK: exit 1 LEDGER-CONFIG-KEY-UNKNOWN
--- dispatch-unbound
    NOTE CHK-LEDGER-ADMIT config_sha 543fade7faed... is the hash of the 643-byte map with 8 key(s): qemu.accel, qemu.cpu, qemu.devices, qemu.hostfwd, qemu.machine, qemu.mem_mb, qemu.smp, qemu.vnc
    NOTE CHK-LEDGER-ADMIT control row has no resolvable parent config (parent_sha sha-baseline); the plan exempts control from the diff rule, so it is admitted on the duplicate check alone
    FATAL CHK-LEDGER-ADMIT LEDGER-DISPATCH-UNBOUND no dispatch record in /workspace/repo/checks/fixtures/ledger-admit/dispatch-unbound: without one this check can only prove the map hashes to the string the row records, never that it is the config the lane dispatched, which is what A8 says. The artefact that has to exist is qemu-cmdline.txt in the lane's out directory - scripts/vm.sh already writes it, one line before QEMU starts - so a row is admitted at dispatch, once the argv is fixed, and not before
    CHK-LEDGER-ADMIT: refused (LEDGER-DISPATCH-UNBOUND)
    PROOF OK: exit 1 LEDGER-DISPATCH-UNBOUND
--- dispatch-mismatch
    NOTE CHK-LEDGER-ADMIT config_sha a256a675ca70... is the hash of the 643-byte map with 8 key(s): qemu.accel, qemu.cpu, qemu.devices, qemu.hostfwd, qemu.machine, qemu.mem_mb, qemu.smp, qemu.vnc
    NOTE CHK-LEDGER-ADMIT control row has no resolvable parent config (parent_sha sha-baseline); the plan exempts control from the diff rule, so it is admitted on the duplicate check alone
    FATAL CHK-LEDGER-ADMIT LEDGER-DISPATCH-MISMATCH qemu.mem_mb is 6144 in the config map and 8192 in the dispatch record /workspace/repo/checks/fixtures/ledger-admit/dispatch-mismatch/qemu-cmdline.txt. The map is not the config this lane dispatched
    CHK-LEDGER-ADMIT: refused (LEDGER-DISPATCH-MISMATCH)
    PROOF OK: exit 1 LEDGER-DISPATCH-MISMATCH
--- dispatch-key-missing
    NOTE CHK-LEDGER-ADMIT config_sha b3bc4b12af53... is the hash of the 618-byte map with 7 key(s): qemu.accel, qemu.cpu, qemu.devices, qemu.hostfwd, qemu.machine, qemu.mem_mb, qemu.smp
    NOTE CHK-LEDGER-ADMIT control row has no resolvable parent config (parent_sha sha-baseline); the plan exempts control from the diff rule, so it is admitted on the duplicate check alone
    FATAL CHK-LEDGER-ADMIT LEDGER-DISPATCH-KEY-MISSING the dispatch record /workspace/repo/checks/fixtures/ledger-admit/dispatch-key-missing/qemu-cmdline.txt fixes qemu.vnc='127.0.0.1:1' and the config map omits it; DEF-3: a key absent from the map is not a key at its default, the map records what was dispatched
    CHK-LEDGER-ADMIT: refused (LEDGER-DISPATCH-KEY-MISSING)
    PROOF OK: exit 1 LEDGER-DISPATCH-KEY-MISSING
--- dispatch-key-unbound
    NOTE CHK-LEDGER-ADMIT config_sha a8e0f85053d3... is the hash of the 669-byte map with 9 key(s): capture.size, qemu.accel, qemu.cpu, qemu.devices, qemu.hostfwd, qemu.machine, qemu.mem_mb, qemu.smp, qemu.vnc
    NOTE CHK-LEDGER-ADMIT control row has no resolvable parent config (parent_sha sha-baseline); the plan exempts control from the diff rule, so it is admitted on the duplicate check alone
    FATAL CHK-LEDGER-ADMIT LEDGER-DISPATCH-KEY-UNBOUND the config map carries capture.size, and DEF-3 includes it, but nothing in the lane's artefacts records the dispatched value: it would have to be a record of the captured framebuffer's size, which no lane artefact carries today (win-capture.sh keeps the PNG, not its dimensions). Admitting it would admit a value on the row's own word
    CHK-LEDGER-ADMIT: refused (LEDGER-DISPATCH-KEY-UNBOUND)
    PROOF OK: exit 1 LEDGER-DISPATCH-KEY-UNBOUND
--- the canonical form is DEF-3's, byte for byte
    PROOF OK: the check hashes what DEF-3 hashes, not what ensure_ascii=False would
--- tmp.gydSZ7bTtY
    FATAL CHK-LEDGER-ADMIT LEDGER-MISSING no ledger at /tmp/tmp.gydSZ7bTtY/ledger.jsonl; there is nothing to admit a row against
    CHK-LEDGER-ADMIT: refused (LEDGER-MISSING)
    PROOF OK: exit 2 LEDGER-MISSING

27/27 cases behaved
```
