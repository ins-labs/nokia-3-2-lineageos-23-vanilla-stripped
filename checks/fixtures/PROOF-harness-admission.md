# The harness's per-variant admission, made to refuse, then to admit

> **Current state (2026-12-23).** This transcript is current: recorded at the head that carries
> the override's own log line, where the gate reports `32/83`. The unenforced fixture declares B8
> (`latency-tier`, not landed). The control and candidate variants are refused on their declared
> gaps, not on a row: every row they declare is enforced. The earlier transcript, recorded at
> `13/79`, is superseded by this one.

Run on 2026-12-23 with `bash checks/fixtures/proof_harness_admission.sh` on this tree, branch
`rule-enforcement`. Every case is a real invocation of `checks/admit_variants.sh`, which is what
`.github/workflows/harness.yml`'s `admission` job runs; the output below is the bar's own, pasted
whole, and the line under each block is the proof's verdict on the exit code, the named refusal and
whether boot work followed.

**Prerequisite.** The transcript was made with `checks/rules.lock` re-agreed for the `gaps:`
support added to `checks/coverage.py` (one line, `CHK-LANE-BAR`). `rules.lock` is merged centrally
in this repository, so that line is not in this patch; without it the gate reports DRIFT on
`CHK-LANE-BAR` and this proof stops at its first section with exit 2 and the command to run. That
is the bar working: nothing is admitted on a gate that is itself unsound.

What each group of cases establishes:

- **A variant with no manifest.** `checks/lanes/harness-<variant>.yml` is the only manifest a
  variant is judged on. A variant the plan job names with no file of its own is refused (35) and
  named, instead of being covered by a neighbour's rows. That is the case a single shared manifest
  would have hidden.
- **Not a claim.** A manifest that is only a comment or `rows: []` (30), one with a key nothing
  reads or a `gaps:` item that names no step (31), one that declares a row twice (33), and one that
  declares a row the plan does not have (32) are all refused by variant name.
- **A step with no row.** A declared `gaps:` entry refuses the variant (38) and prints the step,
  what it claims and what is missing. The override cannot waive it and never stamps `PRE-RULES`:
  the override exists to start a lane on rows that are written down and not enforced, not on rows
  nobody has written.
- **A row written down and not enforced.** Refused (34) with the row id, its rule text and why.
  With `ALLOW_PRE_RULES=on` and no reason the runner refuses itself (37); with a reason the variant
  is admitted, and the run says so itself: `ADMISSION override-read` prints the two values the
  runner read, by variable name, and the `PRE-RULES` stamp carries the flag's value, the reason as
  it was read and every row it went past. The same list goes to the job's step summary. The summary is printed in the
  transcript.
- **Admitted, with no override at all.** A variant whose nine declared rows are all enforced is
  admitted at exit 0, and it is the only variant in the run that reaches boot work: every refusal
  above left no boot marker behind.
- **A name that is not a name.** A variant name becomes a path, so `../etc/passwd` is refused (2)
  rather than read, and admission with no variant named is refused (2) rather than passing on
  nothing.
- **The two variants this repository boots.** `control` and `candidate` are both refused today, by
  name. `control` is refused on A8 (`config_sha` is a field), A9 (`phase-doom` not landed), A11
  (`harness-pin` not landed), A12 (`runner-label` not landed), B4 (`alive()` is a function) and its
  declared gap: the pass's exit code is the job's verdict and no plan row says what that code means.
  `candidate` carries that gap and a second one of its own: the only proof that the booted image is
  the artefact the strip produced is the marker file, and no plan row binds the two.
- **The wiring.** `boot` needs `admission`; the admission job is a matrix over the same `plan`
  output `boot` consumes; it runs `checks/admit_variants.sh` once per variant; a `stage=strip`
  dispatch admits nothing because it boots nothing; the override is a repository variable because
  `workflow_dispatch` is still at its 25-input limit; and the lane bar's other lane,
  `gsi-boot-test-control`, still refuses on exactly its four rows.

What this does not establish: that a variant's manifest lists every row its steps rely on. The bar
judges the claim it is given. The manifests are derived from `harness.yml`'s own steps, one comment
per row naming the step, and reviewed with the workflow; a row the derivation missed would be a row
nobody declared, not a row the bar could catch.

```
== the gate this bar admits on
    coverage: 32/83 rows enforced by a landed, invoked check
    PASS: every row is accounted for, every check serves a row or is declared, every check is invoked, every claim answers a probe issued after it, nothing moved since the lock
    PROOF OK: gate sound, 32/83, nothing to admit on but these rows

== a variant with no manifest of its own is refused, not covered by a neighbour's
--- no manifest for this variant
    == variant absent: /workspace/repo/checks/fixtures/harness-admission/lanes/harness-absent.yml
    plan:     83 rows from https://raw.githubusercontent.com/moos-labs/gsi-boot-review/caab7f6c75b5d05d126334f22999a5c3badec1d9/RULES.md
              sha b7f79448a6c1eccdbb9421fde8387a46d6253d218459290f9920aac22951462f
    checks:   33 registered (23 plan-facing, 3 machinery, 7 repo standards), 23 serve a row
    tokens:   60 classified
    coverage: 32/83 rows enforced by a landed, invoked check
              43 unenforced, 8 name a symbol instead of a check
    NOTE ARCHIVED checks/claims/lane-51008077763: its latest claim checks/claims/lane-51008077763/01.claim.yml cites epoch f1eae4f9a41d, which this lock has passed through; it was judged when it was made
    NOTE 0 claim(s) in 1 unit(s) hold against epoch b7f79448a6c1
    FATAL COVERAGE-LANE LANE-MANIFEST-MISSING /workspace/repo/checks/fixtures/harness-admission/lanes/harness-absent.yml does not exist: a lane that declares no rows makes no claim about what it relies on, so there is nothing to admit it on
    FAIL COVERAGE-LANE lane=/workspace/repo/checks/fixtures/harness-admission/lanes/harness-absent.yml refused (LANE-MANIFEST-MISSING)
    FAIL ADMISSION variant=absent manifest=/workspace/repo/checks/fixtures/harness-admission/lanes/harness-absent.yml refused=35; the boot job for this variant does not run
    PROOF OK: exit 35 LANE-MANIFEST-MISSING, and no boot work for absent
    PROOF OK: the missing manifest is named
    PROOF OK: the variant is named as the refused one
    PROOF OK: and it says boot does not follow

== a manifest that is not a claim
--- a manifest that is only a comment
    == variant blank: /workspace/repo/checks/fixtures/harness-admission/lanes/harness-blank.yml
    plan:     83 rows from https://raw.githubusercontent.com/moos-labs/gsi-boot-review/caab7f6c75b5d05d126334f22999a5c3badec1d9/RULES.md
              sha b7f79448a6c1eccdbb9421fde8387a46d6253d218459290f9920aac22951462f
    checks:   33 registered (23 plan-facing, 3 machinery, 7 repo standards), 23 serve a row
    tokens:   60 classified
    coverage: 32/83 rows enforced by a landed, invoked check
              43 unenforced, 8 name a symbol instead of a check
    NOTE ARCHIVED checks/claims/lane-51008077763: its latest claim checks/claims/lane-51008077763/01.claim.yml cites epoch f1eae4f9a41d, which this lock has passed through; it was judged when it was made
    NOTE 0 claim(s) in 1 unit(s) hold against epoch b7f79448a6c1
    FATAL COVERAGE-LANE LANE-MANIFEST-EMPTY /workspace/repo/checks/fixtures/harness-admission/lanes/harness-blank.yml declares nothing: a manifest is `lane:` and a non-empty `rows:` list
    FAIL COVERAGE-LANE lane=/workspace/repo/checks/fixtures/harness-admission/lanes/harness-blank.yml refused (LANE-MANIFEST-EMPTY)
    FAIL ADMISSION variant=blank manifest=/workspace/repo/checks/fixtures/harness-admission/lanes/harness-blank.yml refused=30; the boot job for this variant does not run
    PROOF OK: exit 30 LANE-MANIFEST-EMPTY, and no boot work for blank
--- rows: []
    == variant empty: /workspace/repo/checks/fixtures/harness-admission/lanes/harness-empty.yml
    plan:     83 rows from https://raw.githubusercontent.com/moos-labs/gsi-boot-review/caab7f6c75b5d05d126334f22999a5c3badec1d9/RULES.md
              sha b7f79448a6c1eccdbb9421fde8387a46d6253d218459290f9920aac22951462f
    checks:   33 registered (23 plan-facing, 3 machinery, 7 repo standards), 23 serve a row
    tokens:   60 classified
    coverage: 32/83 rows enforced by a landed, invoked check
              43 unenforced, 8 name a symbol instead of a check
    NOTE ARCHIVED checks/claims/lane-51008077763: its latest claim checks/claims/lane-51008077763/01.claim.yml cites epoch f1eae4f9a41d, which this lock has passed through; it was judged when it was made
    NOTE 0 claim(s) in 1 unit(s) hold against epoch b7f79448a6c1
    FATAL COVERAGE-LANE LANE-MANIFEST-EMPTY /workspace/repo/checks/fixtures/harness-admission/lanes/harness-empty.yml declares an empty `rows:` list; an empty manifest would admit a lane on no claim at all
    FAIL COVERAGE-LANE lane=harness-empty refused (LANE-MANIFEST-EMPTY)
    FAIL ADMISSION variant=empty manifest=/workspace/repo/checks/fixtures/harness-admission/lanes/harness-empty.yml refused=30; the boot job for this variant does not run
    PROOF OK: exit 30 LANE-MANIFEST-EMPTY, and no boot work for empty
--- a key nothing reads
    == variant malformed: /workspace/repo/checks/fixtures/harness-admission/lanes/harness-malformed.yml
    plan:     83 rows from https://raw.githubusercontent.com/moos-labs/gsi-boot-review/caab7f6c75b5d05d126334f22999a5c3badec1d9/RULES.md
              sha b7f79448a6c1eccdbb9421fde8387a46d6253d218459290f9920aac22951462f
    checks:   33 registered (23 plan-facing, 3 machinery, 7 repo standards), 23 serve a row
    tokens:   60 classified
    coverage: 32/83 rows enforced by a landed, invoked check
              43 unenforced, 8 name a symbol instead of a check
    NOTE ARCHIVED checks/claims/lane-51008077763: its latest claim checks/claims/lane-51008077763/01.claim.yml cites epoch f1eae4f9a41d, which this lock has passed through; it was judged when it was made
    NOTE 0 claim(s) in 1 unit(s) hold against epoch b7f79448a6c1
    FATAL COVERAGE-LANE LANE-MANIFEST-MALFORMED /workspace/repo/checks/fixtures/harness-admission/lanes/harness-malformed.yml has key(s) owner; a manifest is exactly `lane:` and `rows:` and nothing else, so a key nothing reads cannot look like part of the claim
    FAIL COVERAGE-LANE lane=harness-malformed refused (LANE-MANIFEST-MALFORMED)
    FAIL ADMISSION variant=malformed manifest=/workspace/repo/checks/fixtures/harness-admission/lanes/harness-malformed.yml refused=31; the boot job for this variant does not run
    PROOF OK: exit 31 LANE-MANIFEST-MALFORMED, and no boot work for malformed
    PROOF OK: the unknown key is named
--- a gaps: item that names no step
    == variant gap-malformed: /workspace/repo/checks/fixtures/harness-admission/lanes/harness-gap-malformed.yml
    plan:     83 rows from https://raw.githubusercontent.com/moos-labs/gsi-boot-review/caab7f6c75b5d05d126334f22999a5c3badec1d9/RULES.md
              sha b7f79448a6c1eccdbb9421fde8387a46d6253d218459290f9920aac22951462f
    checks:   33 registered (23 plan-facing, 3 machinery, 7 repo standards), 23 serve a row
    tokens:   60 classified
    coverage: 32/83 rows enforced by a landed, invoked check
              43 unenforced, 8 name a symbol instead of a check
    NOTE ARCHIVED checks/claims/lane-51008077763: its latest claim checks/claims/lane-51008077763/01.claim.yml cites epoch f1eae4f9a41d, which this lock has passed through; it was judged when it was made
    NOTE 0 claim(s) in 1 unit(s) hold against epoch b7f79448a6c1
    FATAL COVERAGE-LANE LANE-MANIFEST-MALFORMED /workspace/repo/checks/fixtures/harness-admission/lanes/harness-gap-malformed.yml `gaps:` has an item that is not a sentence naming the step and what is missing: ''
    FAIL COVERAGE-LANE lane=harness-gap-malformed refused (LANE-MANIFEST-MALFORMED)
    FAIL ADMISSION variant=gap-malformed manifest=/workspace/repo/checks/fixtures/harness-admission/lanes/harness-gap-malformed.yml refused=31; the boot job for this variant does not run
    PROOF OK: exit 31 LANE-MANIFEST-MALFORMED, and no boot work for gap-malformed
    PROOF OK: the empty gap item is named
--- a row declared twice
    == variant duplicate: /workspace/repo/checks/fixtures/harness-admission/lanes/harness-duplicate.yml
    plan:     83 rows from https://raw.githubusercontent.com/moos-labs/gsi-boot-review/caab7f6c75b5d05d126334f22999a5c3badec1d9/RULES.md
              sha b7f79448a6c1eccdbb9421fde8387a46d6253d218459290f9920aac22951462f
    checks:   33 registered (23 plan-facing, 3 machinery, 7 repo standards), 23 serve a row
    tokens:   60 classified
    coverage: 32/83 rows enforced by a landed, invoked check
              43 unenforced, 8 name a symbol instead of a check
    NOTE ARCHIVED checks/claims/lane-51008077763: its latest claim checks/claims/lane-51008077763/01.claim.yml cites epoch f1eae4f9a41d, which this lock has passed through; it was judged when it was made
    NOTE 0 claim(s) in 1 unit(s) hold against epoch b7f79448a6c1
    FATAL COVERAGE-LANE LANE-ROW-DUPLICATE row A7 is declared more than once; a duplicate is a count dressed up as a claim
    FAIL COVERAGE-LANE lane=harness-duplicate refused (LANE-ROW-DUPLICATE)
    FAIL ADMISSION variant=duplicate manifest=/workspace/repo/checks/fixtures/harness-admission/lanes/harness-duplicate.yml refused=33; the boot job for this variant does not run
    PROOF OK: exit 33 LANE-ROW-DUPLICATE, and no boot work for duplicate
    PROOF OK: the duplicate is named
--- a row that is not in the plan
    == variant unknown-row: /workspace/repo/checks/fixtures/harness-admission/lanes/harness-unknown-row.yml
    plan:     83 rows from https://raw.githubusercontent.com/moos-labs/gsi-boot-review/caab7f6c75b5d05d126334f22999a5c3badec1d9/RULES.md
              sha b7f79448a6c1eccdbb9421fde8387a46d6253d218459290f9920aac22951462f
    checks:   33 registered (23 plan-facing, 3 machinery, 7 repo standards), 23 serve a row
    tokens:   60 classified
    coverage: 32/83 rows enforced by a landed, invoked check
              43 unenforced, 8 name a symbol instead of a check
    NOTE ARCHIVED checks/claims/lane-51008077763: its latest claim checks/claims/lane-51008077763/01.claim.yml cites epoch f1eae4f9a41d, which this lock has passed through; it was judged when it was made
    NOTE 0 claim(s) in 1 unit(s) hold against epoch b7f79448a6c1
    FATAL COVERAGE-LANE LANE-ROW-UNKNOWN row A99 is not in the plan, so nothing can enforce it
    FAIL COVERAGE-LANE lane=harness-unknown-row refused (LANE-ROW-UNKNOWN)
    FAIL ADMISSION variant=unknown-row manifest=/workspace/repo/checks/fixtures/harness-admission/lanes/harness-unknown-row.yml refused=32; the boot job for this variant does not run
    PROOF OK: exit 32 LANE-ROW-UNKNOWN, and no boot work for unknown-row
    PROOF OK: the unknown row is named

== a step the plan has no row for: the gap, named, and not waivable
--- a declared gap
    == variant gapped: /workspace/repo/checks/fixtures/harness-admission/lanes/harness-gapped.yml
    plan:     83 rows from https://raw.githubusercontent.com/moos-labs/gsi-boot-review/caab7f6c75b5d05d126334f22999a5c3badec1d9/RULES.md
              sha b7f79448a6c1eccdbb9421fde8387a46d6253d218459290f9920aac22951462f
    checks:   33 registered (23 plan-facing, 3 machinery, 7 repo standards), 23 serve a row
    tokens:   60 classified
    coverage: 32/83 rows enforced by a landed, invoked check
              43 unenforced, 8 name a symbol instead of a check
    NOTE ARCHIVED checks/claims/lane-51008077763: its latest claim checks/claims/lane-51008077763/01.claim.yml cites epoch f1eae4f9a41d, which this lock has passed through; it was judged when it was made
    NOTE 0 claim(s) in 1 unit(s) hold against epoch b7f79448a6c1
    FATAL COVERAGE-LANE LANE-STEP-GAP lane harness-gapped declares a step whose plan row is missing: step 'Run the pass': the pass's exit code is the job verdict and no plan row says what that code means; missing: a row that binds the pass's exit to a verdict
    FAIL COVERAGE-LANE lane=harness-gapped refused (LANE-STEP-GAP)
    FAIL ADMISSION variant=gapped manifest=/workspace/repo/checks/fixtures/harness-admission/lanes/harness-gapped.yml refused=38; the boot job for this variant does not run
    PROOF OK: exit 38 LANE-STEP-GAP, and no boot work for gapped
    PROOF OK: the gap is named
    PROOF OK: the missing row is described
--- a declared gap, with the override set and a reason
    ADMISSION override-read variant=gapped ALLOW_PRE_RULES=on ALLOW_PRE_RULES_REASON=proof: trying to waive a gap
    == variant gapped: /workspace/repo/checks/fixtures/harness-admission/lanes/harness-gapped.yml
    plan:     83 rows from https://raw.githubusercontent.com/moos-labs/gsi-boot-review/caab7f6c75b5d05d126334f22999a5c3badec1d9/RULES.md
              sha b7f79448a6c1eccdbb9421fde8387a46d6253d218459290f9920aac22951462f
    checks:   33 registered (23 plan-facing, 3 machinery, 7 repo standards), 23 serve a row
    tokens:   60 classified
    coverage: 32/83 rows enforced by a landed, invoked check
              43 unenforced, 8 name a symbol instead of a check
    NOTE ARCHIVED checks/claims/lane-51008077763: its latest claim checks/claims/lane-51008077763/01.claim.yml cites epoch f1eae4f9a41d, which this lock has passed through; it was judged when it was made
    NOTE 0 claim(s) in 1 unit(s) hold against epoch b7f79448a6c1
    FATAL COVERAGE-LANE LANE-STEP-GAP lane harness-gapped declares a step whose plan row is missing: step 'Run the pass': the pass's exit code is the job verdict and no plan row says what that code means; missing: a row that binds the pass's exit to a verdict
    FAIL COVERAGE-LANE lane=harness-gapped refused (LANE-STEP-GAP)
    FAIL ADMISSION variant=gapped manifest=/workspace/repo/checks/fixtures/harness-admission/lanes/harness-gapped.yml refused=38; the boot job for this variant does not run
    PROOF OK: exit 38, the override cannot waive a gap and never stamps PRE-RULES

== a row that is written down and not enforced: refused, then taken past by a signed override
--- a row with no landed check
    == variant unenforced: /workspace/repo/checks/fixtures/harness-admission/lanes/harness-unenforced.yml
    plan:     83 rows from https://raw.githubusercontent.com/moos-labs/gsi-boot-review/caab7f6c75b5d05d126334f22999a5c3badec1d9/RULES.md
              sha b7f79448a6c1eccdbb9421fde8387a46d6253d218459290f9920aac22951462f
    checks:   33 registered (23 plan-facing, 3 machinery, 7 repo standards), 23 serve a row
    tokens:   60 classified
    coverage: 32/83 rows enforced by a landed, invoked check
              43 unenforced, 8 name a symbol instead of a check
    NOTE ARCHIVED checks/claims/lane-51008077763: its latest claim checks/claims/lane-51008077763/01.claim.yml cites epoch f1eae4f9a41d, which this lock has passed through; it was judged when it was made
    NOTE 0 claim(s) in 1 unit(s) hold against epoch b7f79448a6c1
    FATAL COVERAGE-LANE LANE-ROW-UNENFORCED row B8 is not enforced: the check it names is not landed in this repository: latency-tier. Its rule: Latency: host p95 ≤5 s, guest p95 ≤15 s, hard FAIL >15 s, no reply 60 s = FAIL; p50/p95 recorded
    FAIL COVERAGE-LANE lane=harness-unenforced refused (LANE-ROW-UNENFORCED)
    FAIL ADMISSION variant=unenforced manifest=/workspace/repo/checks/fixtures/harness-admission/lanes/harness-unenforced.yml refused=34; the boot job for this variant does not run
    PROOF OK: exit 34 LANE-ROW-UNENFORCED, and no boot work for unenforced
    PROOF OK: the row and its rule are named
    PROOF OK: the reason names the missing check
--- the same variant, override on, no reason
    FATAL ADMISSION NO-REASON ALLOW_PRE_RULES=on for variant unenforced and no reason: an override nobody signed is the switch this bar replaces
    PROOF OK: exit 37, an override nobody signed admits nothing
--- the same variant, override on, with a reason
    ADMISSION override-read variant=unenforced ALLOW_PRE_RULES=on ALLOW_PRE_RULES_REASON=proof: showing the stamped override
    == variant unenforced: /workspace/repo/checks/fixtures/harness-admission/lanes/harness-unenforced.yml
    plan:     83 rows from https://raw.githubusercontent.com/moos-labs/gsi-boot-review/caab7f6c75b5d05d126334f22999a5c3badec1d9/RULES.md
              sha b7f79448a6c1eccdbb9421fde8387a46d6253d218459290f9920aac22951462f
    checks:   33 registered (23 plan-facing, 3 machinery, 7 repo standards), 23 serve a row
    tokens:   60 classified
    coverage: 32/83 rows enforced by a landed, invoked check
              43 unenforced, 8 name a symbol instead of a check
    NOTE ARCHIVED checks/claims/lane-51008077763: its latest claim checks/claims/lane-51008077763/01.claim.yml cites epoch f1eae4f9a41d, which this lock has passed through; it was judged when it was made
    NOTE 0 claim(s) in 1 unit(s) hold against epoch b7f79448a6c1
    PRE-RULES lane=harness-unenforced actor=proof run=0000 attempt=1 reason='proof: showing the stamped override' rows_past=1 allow_pre_rules=on
    PRE-RULES row B8 is not enforced: the check it names is not landed in this repository: latency-tier. Its rule: Latency: host p95 ≤5 s, guest p95 ≤15 s, hard FAIL >15 s, no reply 60 s = FAIL; p50/p95 recorded
    WARN COVERAGE-LANE lane=harness-unenforced admitted PRE-RULES past 1 unenforced row(s): B8
    PASS ADMISSION variant=unenforced manifest=/workspace/repo/checks/fixtures/harness-admission/lanes/harness-unenforced.yml
    -- step summary written by that run:
    ## Lane admission: harness-unenforced

    **PRE-RULES.** This run went past 1 unenforced row(s) with an override by proof (run 0000, attempt 1): proof: showing the stamped override

    - row B8 is not enforced: the check it names is not landed in this repository: latency-tier. Its rule: Latency: host p95 ≤5 s, guest p95 ≤15 s, hard FAIL >15 s, no reply 60 s = FAIL; p50/p95 recorded
    PROOF OK: exit 0, PRE-RULES stamped with the actor, the run, the reason and the flag value
    PROOF OK: the run's log carries the two values it read, by variable name

== a variant whose rows are all enforced, admitted with no override at all
--- every declared row enforced
    == variant admitted: /workspace/repo/checks/fixtures/harness-admission/lanes/harness-admitted.yml
    plan:     83 rows from https://raw.githubusercontent.com/moos-labs/gsi-boot-review/caab7f6c75b5d05d126334f22999a5c3badec1d9/RULES.md
              sha b7f79448a6c1eccdbb9421fde8387a46d6253d218459290f9920aac22951462f
    checks:   33 registered (23 plan-facing, 3 machinery, 7 repo standards), 23 serve a row
    tokens:   60 classified
    coverage: 32/83 rows enforced by a landed, invoked check
              43 unenforced, 8 name a symbol instead of a check
    NOTE ARCHIVED checks/claims/lane-51008077763: its latest claim checks/claims/lane-51008077763/01.claim.yml cites epoch f1eae4f9a41d, which this lock has passed through; it was judged when it was made
    NOTE 0 claim(s) in 1 unit(s) hold against epoch b7f79448a6c1
    lane:     harness-admitted (/workspace/repo/checks/fixtures/harness-admission/lanes/harness-admitted.yml)
    rows:     9 declared, all enforced by a landed, invoked check
    gaps:     none declared, so every step's reliance is a row above
    PASS COVERAGE-LANE lane=harness-admitted admitted: every row it declares is enforced
    PASS ADMISSION variant=admitted manifest=/workspace/repo/checks/fixtures/harness-admission/lanes/harness-admitted.yml
    PROOF OK: exit 0 admitted, and it is the variant that reaches boot work
    PROOF OK: the variant is admitted by name
    PROOF OK: the manifest is named
    PROOF OK: an empty gaps: list is a claim, not silence
    PROOF OK: the admitted variant is the one that reaches boot work

== a variant name that is not a name cannot name a manifest
    FATAL ADMISSION BAD-VARIANT '../etc/passwd' is not a variant name: a variant names its own manifest, so it cannot be a path
    PROOF OK: exit 2, a path is not a variant
--- admission with no variant named
    FATAL ADMISSION no variant named: admission with no variant would admit nothing and pass
    PROOF OK: exit 2, admission of nothing is not a pass

== the two variants this repo actually boots
--- variant control, on its own manifest
    == variant control: /workspace/repo/checks/lanes/harness-control.yml
    plan:     83 rows from https://raw.githubusercontent.com/moos-labs/gsi-boot-review/caab7f6c75b5d05d126334f22999a5c3badec1d9/RULES.md
              sha b7f79448a6c1eccdbb9421fde8387a46d6253d218459290f9920aac22951462f
    checks:   33 registered (23 plan-facing, 3 machinery, 7 repo standards), 23 serve a row
    tokens:   60 classified
    coverage: 32/83 rows enforced by a landed, invoked check
              43 unenforced, 8 name a symbol instead of a check
    NOTE ARCHIVED checks/claims/lane-51008077763: its latest claim checks/claims/lane-51008077763/01.claim.yml cites epoch f1eae4f9a41d, which this lock has passed through; it was judged when it was made
    NOTE 0 claim(s) in 1 unit(s) hold against epoch b7f79448a6c1
    FATAL COVERAGE-LANE LANE-STEP-GAP lane harness-control declares a step whose plan row is missing: step 'Finish pass and report verdict': the job's verdict is run-pass.sh's exit code, and no plan row says what that code means for a harness pass (A18 covers the suite's exit, B13 the log agent's verdict.json); missing: a row that binds run-pass.sh's exit to a verdict
    FAIL COVERAGE-LANE lane=harness-control refused (LANE-STEP-GAP)
    FAIL ADMISSION variant=control manifest=/workspace/repo/checks/lanes/harness-control.yml refused=38; the boot job for this variant does not run
    PROOF OK: exit 38, the control variant is refused by name
    PROOF OK: no row is unenforced; the refusal is the gap
    PROOF OK: the refusal names the declared gap
--- variant candidate, on its own manifest
    == variant candidate: /workspace/repo/checks/lanes/harness-candidate.yml
    plan:     83 rows from https://raw.githubusercontent.com/moos-labs/gsi-boot-review/caab7f6c75b5d05d126334f22999a5c3badec1d9/RULES.md
              sha b7f79448a6c1eccdbb9421fde8387a46d6253d218459290f9920aac22951462f
    checks:   33 registered (23 plan-facing, 3 machinery, 7 repo standards), 23 serve a row
    tokens:   60 classified
    coverage: 32/83 rows enforced by a landed, invoked check
              43 unenforced, 8 name a symbol instead of a check
    NOTE ARCHIVED checks/claims/lane-51008077763: its latest claim checks/claims/lane-51008077763/01.claim.yml cites epoch f1eae4f9a41d, which this lock has passed through; it was judged when it was made
    NOTE 0 claim(s) in 1 unit(s) hold against epoch b7f79448a6c1
    FATAL COVERAGE-LANE LANE-STEP-GAP lane harness-candidate declares a step whose plan row is missing: step 'Finish pass and report verdict': the job's verdict is run-pass.sh's exit code, and no plan row says what that code means for a harness pass (A18 covers the suite's exit, B13 the log agent's verdict.json); missing: a row that binds run-pass.sh's exit to a verdict
    FATAL COVERAGE-LANE LANE-STEP-GAP lane harness-candidate declares a step whose plan row is missing: steps 'download-artifact' and 'Materialize the image under test': the candidate boots whatever the strip job uploaded, and the only proof that the running image is that artefact is the marker file the pass looks for; no plan row binds the artefact booted to the strip's own record (strip-result.json, removed.paths), and A16's same-artifact triple is about progress claims, not image identity; missing: a row that names the artefact-identity claim for a stripped image
    FAIL COVERAGE-LANE lane=harness-candidate refused (LANE-STEP-GAP)
    FAIL ADMISSION variant=candidate manifest=/workspace/repo/checks/lanes/harness-candidate.yml refused=38; the boot job for this variant does not run
    PROOF OK: exit 38, the candidate variant is refused by name
    PROOF OK: the candidate's own gap is named
    PROOF OK: and it is the candidate that has it

== the wiring: admission is a job of its own, one leg per variant, before boot
    PROOF OK: boot waits for admission
    PROOF OK: admission runs on the plan's own variant list
    PROOF OK: admission runs the per-variant bar
    PROOF OK: a strip-only dispatch boots nothing, so it admits nothing
    PROOF OK: the override is a repository variable, not a dispatch input
    PROOF OK: workflow_dispatch declares 25 inputs, which is both the count the bar knows and GitHub's ceiling
    PROOF OK: the log agent's switch is a repository variable, so it costs no dispatch input

== the lane bar's other lanes are untouched by any of this
--- checks/lanes/gsi-boot-test-control.yml
    PASS COVERAGE-LANE lane=gsi-boot-test-control admitted: every row it declares is enforced
    PROOF OK: the control lane is admitted, and nothing in this change touched it

44/44 checks behaved
```
