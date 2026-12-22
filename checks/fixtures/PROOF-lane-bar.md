# The lane bar, made to refuse, then to admit

> **Current state (2026-12-22, after the A11/A10/C6/A15 increment).** The transcripts below were
> recorded before A11 became enforced by `CHK-HARNESS-PIN`, so they print `13/79` and name A11 as
> the unenforced row. The number is now `17/79`, and the unenforced fixture declares B8
> (`latency-tier`, still not landed) instead of A11. The control and candidate variants are still
> refused, on their declared gaps rather than on a row. Re-run the proof for the current output;
> what follows is kept as the record of what the bar did before.


Run on 2026-12-22 with `bash checks/fixtures/proof_lane_bar.sh` on this tree, branch
`rule-enforcement`. Every case is a real invocation of `checks/coverage.py`; the output below is
the gate's own, pasted whole, and the line under each block is the proof's verdict on the exit code
and the named refusal.

The bar this proves: a lane is admitted when the plan rows its own steps rely on are enforced, not
when the plan is 79/79. What each group of cases establishes:

- **Not a claim.** A manifest that is not there (35), one with nothing in it or `rows: []` (30), one
  with no `rows:` key, a key nothing reads, or an item that is not a row id (31) are all refused.
  None of them can admit a lane on an empty or vague claim.
- **A claim the plan cannot back.** A row that is not in the plan (32), a row declared twice (33),
  a row the plan declares UNENFORCED, a row whose check is not landed, and rows that name only
  symbols (34) are refused, each with its row id, its rule text and the reason it is not enforced.
- **The real lane.** `checks/lanes/gsi-boot-test-control.yml` is refused on exactly four rows: A8
  (`config_sha` is a field), A9 (`phase-doom` not landed), A12 (`runner-label` not landed) and B4
  (`alive()` is a function). That is the honest state of the control lane today, and it is why the
  lane workflow's admission job fails unless the override is used.
- **The override.** It is refused with no reason (37), it cannot waive a row that is not in the
  plan, and when it is used properly the run prints `PRE-RULES` with the actor, the run id, the
  reason and all four rows, and writes the same list into the job's step summary. The summary file
  written during the run is printed in the transcript.
- **A gate that is failing.** With the plan moved under the gate (`--rules-file` at a plan the lock
  never agreed with), the lane is refused (36) even with the override set, because a lane admitted
  on numbers the gate could not produce is admitted on nothing.
- **Two different bars.** `--lane` with `--min-coverage`, and `--allow-pre-rules` with no `--lane`,
  are refused as argument errors (20): the global percentage is not a lane's admission.
- **Admitted, last.** A manifest whose nine rows are all enforced is admitted at exit 0, and the
  global gate still prints `coverage: 9/79` and `PASS` at exit 0 with none of this changed.

What this does not establish: that a manifest lists the rows its lane actually relies on. The bar
judges the claim it is given; it cannot know whether the claim is complete. That is why each
manifest carries its lane's name and why the rows are reviewed with the lane.

```
== a manifest that is not there, or not a claim
--- no manifest at that path
    plan:     79 rows from https://raw.githubusercontent.com/moos-labs/gsi-boot-review/45a62d464ee4741724d57874a2125150432bf85d/RULES.md
              sha 731b996f54b8994410772570042186cb2d9447b2eb37b948465927d6e6ec2a47
    checks:   13 registered (4 plan-facing, 2 machinery, 7 repo standards), 4 serve a row
    tokens:   59 classified
    coverage: 9/79 rows enforced by a landed, invoked check
              60 unenforced, 10 name a symbol instead of a check
    NOTE no claim records under checks/claims; nothing to answer for epoch 731b996f54b8
    FATAL COVERAGE-LANE LANE-MANIFEST-MISSING /tmp/repo/checks/fixtures/lane-bar/absent.yml does not exist: a lane that declares no rows makes no claim about what it relies on, so there is nothing to admit it on
    FAIL COVERAGE-LANE lane=checks/fixtures/lane-bar/absent.yml refused (LANE-MANIFEST-MISSING)
    PROOF OK: exit 35 LANE-MANIFEST-MISSING
--- a manifest with nothing in it
    plan:     79 rows from https://raw.githubusercontent.com/moos-labs/gsi-boot-review/45a62d464ee4741724d57874a2125150432bf85d/RULES.md
              sha 731b996f54b8994410772570042186cb2d9447b2eb37b948465927d6e6ec2a47
    checks:   13 registered (4 plan-facing, 2 machinery, 7 repo standards), 4 serve a row
    tokens:   59 classified
    coverage: 9/79 rows enforced by a landed, invoked check
              60 unenforced, 10 name a symbol instead of a check
    NOTE no claim records under checks/claims; nothing to answer for epoch 731b996f54b8
    FATAL COVERAGE-LANE LANE-MANIFEST-EMPTY /tmp/repo/checks/fixtures/lane-bar/empty.yml declares nothing: a manifest is `lane:` and a non-empty `rows:` list
    FAIL COVERAGE-LANE lane=/tmp/repo/checks/fixtures/lane-bar/empty.yml refused (LANE-MANIFEST-EMPTY)
    PROOF OK: exit 30 LANE-MANIFEST-EMPTY
--- rows: []
    plan:     79 rows from https://raw.githubusercontent.com/moos-labs/gsi-boot-review/45a62d464ee4741724d57874a2125150432bf85d/RULES.md
              sha 731b996f54b8994410772570042186cb2d9447b2eb37b948465927d6e6ec2a47
    checks:   13 registered (4 plan-facing, 2 machinery, 7 repo standards), 4 serve a row
    tokens:   59 classified
    coverage: 9/79 rows enforced by a landed, invoked check
              60 unenforced, 10 name a symbol instead of a check
    NOTE no claim records under checks/claims; nothing to answer for epoch 731b996f54b8
    FATAL COVERAGE-LANE LANE-MANIFEST-EMPTY /tmp/repo/checks/fixtures/lane-bar/rows-empty.yml declares an empty `rows:` list; an empty manifest would admit a lane on no claim at all
    FAIL COVERAGE-LANE lane=fixture-rows-empty refused (LANE-MANIFEST-EMPTY)
    PROOF OK: exit 30 LANE-MANIFEST-EMPTY
--- no rows: key at all
    plan:     79 rows from https://raw.githubusercontent.com/moos-labs/gsi-boot-review/45a62d464ee4741724d57874a2125150432bf85d/RULES.md
              sha 731b996f54b8994410772570042186cb2d9447b2eb37b948465927d6e6ec2a47
    checks:   13 registered (4 plan-facing, 2 machinery, 7 repo standards), 4 serve a row
    tokens:   59 classified
    coverage: 9/79 rows enforced by a landed, invoked check
              60 unenforced, 10 name a symbol instead of a check
    NOTE no claim records under checks/claims; nothing to answer for epoch 731b996f54b8
    FATAL COVERAGE-LANE LANE-MANIFEST-MALFORMED /tmp/repo/checks/fixtures/lane-bar/no-rows.yml has no `rows:` list; a manifest with no rows is not a claim
    FAIL COVERAGE-LANE lane=fixture-no-rows refused (LANE-MANIFEST-MALFORMED)
    PROOF OK: exit 31 LANE-MANIFEST-MALFORMED
--- a key nothing reads
    plan:     79 rows from https://raw.githubusercontent.com/moos-labs/gsi-boot-review/45a62d464ee4741724d57874a2125150432bf85d/RULES.md
              sha 731b996f54b8994410772570042186cb2d9447b2eb37b948465927d6e6ec2a47
    checks:   13 registered (4 plan-facing, 2 machinery, 7 repo standards), 4 serve a row
    tokens:   59 classified
    coverage: 9/79 rows enforced by a landed, invoked check
              60 unenforced, 10 name a symbol instead of a check
    NOTE no claim records under checks/claims; nothing to answer for epoch 731b996f54b8
    FATAL COVERAGE-LANE LANE-MANIFEST-MALFORMED /tmp/repo/checks/fixtures/lane-bar/unknown-key.yml has key(s) owner; a manifest is exactly `lane:` and `rows:` and nothing else, so a key nothing reads cannot look like part of the claim
    FAIL COVERAGE-LANE lane=fixture-unknown-key refused (LANE-MANIFEST-MALFORMED)
    PROOF OK: exit 31 LANE-MANIFEST-MALFORMED
    PROOF OK: the unknown key is named
--- an item that is not a row id
    plan:     79 rows from https://raw.githubusercontent.com/moos-labs/gsi-boot-review/45a62d464ee4741724d57874a2125150432bf85d/RULES.md
              sha 731b996f54b8994410772570042186cb2d9447b2eb37b948465927d6e6ec2a47
    checks:   13 registered (4 plan-facing, 2 machinery, 7 repo standards), 4 serve a row
    tokens:   59 classified
    coverage: 9/79 rows enforced by a landed, invoked check
              60 unenforced, 10 name a symbol instead of a check
    NOTE no claim records under checks/claims; nothing to answer for epoch 731b996f54b8
    FATAL COVERAGE-LANE LANE-MANIFEST-MALFORMED /tmp/repo/checks/fixtures/lane-bar/bad-id.yml `rows:` item 'a7' is not a row id (want something like A1)
    FAIL COVERAGE-LANE lane=fixture-bad-id refused (LANE-MANIFEST-MALFORMED)
    PROOF OK: exit 31 LANE-MANIFEST-MALFORMED
    PROOF OK: the bad item is named

== a claim about rows the plan cannot back
--- a row that is not in the plan
    plan:     79 rows from https://raw.githubusercontent.com/moos-labs/gsi-boot-review/45a62d464ee4741724d57874a2125150432bf85d/RULES.md
              sha 731b996f54b8994410772570042186cb2d9447b2eb37b948465927d6e6ec2a47
    checks:   13 registered (4 plan-facing, 2 machinery, 7 repo standards), 4 serve a row
    tokens:   59 classified
    coverage: 9/79 rows enforced by a landed, invoked check
              60 unenforced, 10 name a symbol instead of a check
    NOTE no claim records under checks/claims; nothing to answer for epoch 731b996f54b8
    FATAL COVERAGE-LANE LANE-ROW-UNKNOWN row A99 is not in the plan, so nothing can enforce it
    FAIL COVERAGE-LANE lane=fixture-unknown-row refused (LANE-ROW-UNKNOWN)
    PROOF OK: exit 32 LANE-ROW-UNKNOWN
    PROOF OK: the unknown row is named
--- a row declared twice
    plan:     79 rows from https://raw.githubusercontent.com/moos-labs/gsi-boot-review/45a62d464ee4741724d57874a2125150432bf85d/RULES.md
              sha 731b996f54b8994410772570042186cb2d9447b2eb37b948465927d6e6ec2a47
    checks:   13 registered (4 plan-facing, 2 machinery, 7 repo standards), 4 serve a row
    tokens:   59 classified
    coverage: 9/79 rows enforced by a landed, invoked check
              60 unenforced, 10 name a symbol instead of a check
    NOTE no claim records under checks/claims; nothing to answer for epoch 731b996f54b8
    FATAL COVERAGE-LANE LANE-ROW-DUPLICATE row A7 is declared more than once; a duplicate is a count dressed up as a claim
    FAIL COVERAGE-LANE lane=fixture-duplicate refused (LANE-ROW-DUPLICATE)
    PROOF OK: exit 33 LANE-ROW-DUPLICATE
    PROOF OK: the duplicate is named
--- a row the plan declares UNENFORCED
    plan:     79 rows from https://raw.githubusercontent.com/moos-labs/gsi-boot-review/45a62d464ee4741724d57874a2125150432bf85d/RULES.md
              sha 731b996f54b8994410772570042186cb2d9447b2eb37b948465927d6e6ec2a47
    checks:   13 registered (4 plan-facing, 2 machinery, 7 repo standards), 4 serve a row
    tokens:   59 classified
    coverage: 9/79 rows enforced by a landed, invoked check
              60 unenforced, 10 name a symbol instead of a check
    NOTE no claim records under checks/claims; nothing to answer for epoch 731b996f54b8
    FATAL COVERAGE-LANE LANE-ROW-UNENFORCED row A1 is not enforced: the plan declares it UNENFORCED. Its rule: No execution before Muhammad's explicit go; stop orders bind at stated scope, never widened to Slack, never narrowed
    FAIL COVERAGE-LANE lane=fixture-unenforced-declared refused (LANE-ROW-UNENFORCED)
    PROOF OK: exit 34 LANE-ROW-UNENFORCED
    PROOF OK: the row and its rule are named
--- a row whose check is not landed
    plan:     79 rows from https://raw.githubusercontent.com/moos-labs/gsi-boot-review/45a62d464ee4741724d57874a2125150432bf85d/RULES.md
              sha 731b996f54b8994410772570042186cb2d9447b2eb37b948465927d6e6ec2a47
    checks:   13 registered (4 plan-facing, 2 machinery, 7 repo standards), 4 serve a row
    tokens:   59 classified
    coverage: 9/79 rows enforced by a landed, invoked check
              60 unenforced, 10 name a symbol instead of a check
    NOTE no claim records under checks/claims; nothing to answer for epoch 731b996f54b8
    FATAL COVERAGE-LANE LANE-ROW-UNENFORCED row A9 is not enforced: the check it names is not landed in this repository: phase-doom. Its rule: Phase doom: boot 900 s, settle +1800 s, cap 2700 s
    FAIL COVERAGE-LANE lane=fixture-not-landed refused (LANE-ROW-UNENFORCED)
    PROOF OK: exit 34 LANE-ROW-UNENFORCED
    PROOF OK: the missing check is named
--- rows that are only symbols
    plan:     79 rows from https://raw.githubusercontent.com/moos-labs/gsi-boot-review/45a62d464ee4741724d57874a2125150432bf85d/RULES.md
              sha 731b996f54b8994410772570042186cb2d9447b2eb37b948465927d6e6ec2a47
    checks:   13 registered (4 plan-facing, 2 machinery, 7 repo standards), 4 serve a row
    tokens:   59 classified
    coverage: 9/79 rows enforced by a landed, invoked check
              60 unenforced, 10 name a symbol instead of a check
    NOTE no claim records under checks/claims; nothing to answer for epoch 731b996f54b8
    FATAL COVERAGE-LANE LANE-ROW-UNENFORCED row A8 is not enforced: it names `config_sha`, a field, function or symbol rather than a check. Its rule: Control lane pinned: arm64, 4 cores, `-m 8192`, ramfb 1280x800; 12288 wave-2 only
    FATAL COVERAGE-LANE LANE-ROW-UNENFORCED row B4 is not enforced: it names `alive()`, a field, function or symbol rather than a check. Its rule: Heartbeat every 10 s/source; age >15 s = FAIL; cycle-start age >60 s = FAIL before challenge
    FAIL COVERAGE-LANE lane=fixture-symbol-only refused (LANE-ROW-UNENFORCED)
    PROOF OK: exit 34 LANE-ROW-UNENFORCED
    PROOF OK: a symbol is named as a symbol
    PROOF OK: a symbol is named as a symbol (2)

== the real lane this bar was built for
--- the control lane manifest
    plan:     79 rows from https://raw.githubusercontent.com/moos-labs/gsi-boot-review/45a62d464ee4741724d57874a2125150432bf85d/RULES.md
              sha 731b996f54b8994410772570042186cb2d9447b2eb37b948465927d6e6ec2a47
    checks:   13 registered (4 plan-facing, 2 machinery, 7 repo standards), 4 serve a row
    tokens:   59 classified
    coverage: 9/79 rows enforced by a landed, invoked check
              60 unenforced, 10 name a symbol instead of a check
    NOTE no claim records under checks/claims; nothing to answer for epoch 731b996f54b8
    FATAL COVERAGE-LANE LANE-ROW-UNENFORCED row A8 is not enforced: it names `config_sha`, a field, function or symbol rather than a check. Its rule: Control lane pinned: arm64, 4 cores, `-m 8192`, ramfb 1280x800; 12288 wave-2 only
    FATAL COVERAGE-LANE LANE-ROW-UNENFORCED row A9 is not enforced: the check it names is not landed in this repository: phase-doom. Its rule: Phase doom: boot 900 s, settle +1800 s, cap 2700 s
    FATAL COVERAGE-LANE LANE-ROW-UNENFORCED row A12 is not enforced: the check it names is not landed in this repository: runner-label. Its rule: x86 forbidden, arm64 only, TCG no KVM
    FATAL COVERAGE-LANE LANE-ROW-UNENFORCED row B4 is not enforced: it names `alive()`, a field, function or symbol rather than a check. Its rule: Heartbeat every 10 s/source; age >15 s = FAIL; cycle-start age >60 s = FAIL before challenge
    FAIL COVERAGE-LANE lane=gsi-boot-test-control refused (LANE-ROW-UNENFORCED)
    PROOF OK: exit 34 LANE-ROW-UNENFORCED
    PROOF OK: A8 is named
    PROOF OK: A9 is named
    PROOF OK: A12 is named
    PROOF OK: B4 is named
    PROOF OK: exactly the four rows this lane needs and does not have

== the override: narrow, attributable, and loud
--- override with no reason
    plan:     79 rows from https://raw.githubusercontent.com/moos-labs/gsi-boot-review/45a62d464ee4741724d57874a2125150432bf85d/RULES.md
              sha 731b996f54b8994410772570042186cb2d9447b2eb37b948465927d6e6ec2a47
    checks:   13 registered (4 plan-facing, 2 machinery, 7 repo standards), 4 serve a row
    tokens:   59 classified
    coverage: 9/79 rows enforced by a landed, invoked check
              60 unenforced, 10 name a symbol instead of a check
    NOTE no claim records under checks/claims; nothing to answer for epoch 731b996f54b8
    FATAL COVERAGE-LANE LANE-OVERRIDE-UNATTRIBUTED --allow-pre-rules was set with no reason; an override nobody signed is the switch this bar replaces. Pass --allow-pre-rules-reason with who is taking the lane past its rows and why
    FAIL COVERAGE-LANE lane=gsi-boot-test-control refused (LANE-OVERRIDE-UNATTRIBUTED)
    PROOF OK: exit 37 LANE-OVERRIDE-UNATTRIBUTED
--- override cannot waive an unknown row
    plan:     79 rows from https://raw.githubusercontent.com/moos-labs/gsi-boot-review/45a62d464ee4741724d57874a2125150432bf85d/RULES.md
              sha 731b996f54b8994410772570042186cb2d9447b2eb37b948465927d6e6ec2a47
    checks:   13 registered (4 plan-facing, 2 machinery, 7 repo standards), 4 serve a row
    tokens:   59 classified
    coverage: 9/79 rows enforced by a landed, invoked check
              60 unenforced, 10 name a symbol instead of a check
    NOTE no claim records under checks/claims; nothing to answer for epoch 731b996f54b8
    FATAL COVERAGE-LANE LANE-ROW-UNKNOWN row A99 is not in the plan, so nothing can enforce it
    FAIL COVERAGE-LANE lane=fixture-unknown-row refused (LANE-ROW-UNKNOWN)
    PROOF OK: exit 32 LANE-ROW-UNKNOWN
    PROOF OK: the unknown row is still refused under override
--- override with a reason, on the real control lane
    plan:     79 rows from https://raw.githubusercontent.com/moos-labs/gsi-boot-review/45a62d464ee4741724d57874a2125150432bf85d/RULES.md
              sha 731b996f54b8994410772570042186cb2d9447b2eb37b948465927d6e6ec2a47
    checks:   13 registered (4 plan-facing, 2 machinery, 7 repo standards), 4 serve a row
    tokens:   59 classified
    coverage: 9/79 rows enforced by a landed, invoked check
              60 unenforced, 10 name a symbol instead of a check
    NOTE no claim records under checks/claims; nothing to answer for epoch 731b996f54b8
    PRE-RULES lane=gsi-boot-test-control actor=proof run=0000 attempt=1 reason='proof: showing the stamped override' rows_past=4
    PRE-RULES row A8 is not enforced: it names `config_sha`, a field, function or symbol rather than a check. Its rule: Control lane pinned: arm64, 4 cores, `-m 8192`, ramfb 1280x800; 12288 wave-2 only
    PRE-RULES row A9 is not enforced: the check it names is not landed in this repository: phase-doom. Its rule: Phase doom: boot 900 s, settle +1800 s, cap 2700 s
    PRE-RULES row A12 is not enforced: the check it names is not landed in this repository: runner-label. Its rule: x86 forbidden, arm64 only, TCG no KVM
    PRE-RULES row B4 is not enforced: it names `alive()`, a field, function or symbol rather than a check. Its rule: Heartbeat every 10 s/source; age >15 s = FAIL; cycle-start age >60 s = FAIL before challenge
    WARN COVERAGE-LANE lane=gsi-boot-test-control admitted PRE-RULES past 4 unenforced row(s): A8, A9, A12, B4
    -- step summary written by that run:
    ## Lane admission: gsi-boot-test-control

    **PRE-RULES.** This run went past 4 unenforced row(s) with an override by proof (run 0000, attempt 1): proof: showing the stamped override

    - row A8 is not enforced: it names `config_sha`, a field, function or symbol rather than a check. Its rule: Control lane pinned: arm64, 4 cores, `-m 8192`, ramfb 1280x800; 12288 wave-2 only
    - row A9 is not enforced: the check it names is not landed in this repository: phase-doom. Its rule: Phase doom: boot 900 s, settle +1800 s, cap 2700 s
    - row A12 is not enforced: the check it names is not landed in this repository: runner-label. Its rule: x86 forbidden, arm64 only, TCG no KVM
    - row B4 is not enforced: it names `alive()`, a field, function or symbol rather than a check. Its rule: Heartbeat every 10 s/source; age >15 s = FAIL; cycle-start age >60 s = FAIL before challenge
    PROOF OK: exit 0, PRE-RULES stamped with the actor, the run and the reason
    PROOF OK: PRE-RULES names A8
    PROOF OK: the step summary names A8
    PROOF OK: PRE-RULES names A9
    PROOF OK: the step summary names A9
    PROOF OK: PRE-RULES names A12
    PROOF OK: the step summary names A12
    PROOF OK: PRE-RULES names B4
    PROOF OK: the step summary names B4
    PROOF OK: the step summary carries the PRE-RULES stamp

== the bar cannot be stepped over by a gate that is itself failing
--- a plan the lock never agreed with
    plan:     1 rows from /tmp/repo/checks/fixtures/lane-bar/plan-moved.md
              sha 3e38377e1c98e8c9e6b48a8fc7d1234fbd5eb64df3b79abc8c7c687ce127d82f
    checks:   13 registered (4 plan-facing, 2 machinery, 7 repo standards), 0 serve a row
    tokens:   59 classified
    coverage: 0/1 rows enforced by a landed, invoked check
              1 unenforced, 0 name a symbol instead of a check
    NOTE no claim records under checks/claims; nothing to answer for epoch 731b996f54b8
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports CHECK-ORPHANED: check CHK-BYPASS-SCAN is registered to serve the plan and no row resolves to it
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports CHECK-ORPHANED: check CHK-LEDGER-ADMIT is registered to serve the plan and no row resolves to it
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports CHECK-ORPHANED: check CHK-LOGTEST is registered to serve the plan and no row resolves to it
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports CHECK-ORPHANED: check CHK-STABILITY-GATE is registered to serve the plan and no row resolves to it
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: the plan's content hashes to 3e38377e1c98e8c9e6b48a8fc7d1234fbd5eb64df3b79abc8c7c687ce127d82f and checks/rules.lock records 731b996f54b8994410772570042186cb2d9447b2eb37b948465927d6e6ec2a47; run checks/coverage.py --update-lock in this change
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: row A1 changed since checks/rules.lock; none of its checks changed, and a rule and the checks that enforce it are reviewed together
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row A10, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row A11, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row A12, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row A13, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row A14, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row A15, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row A16, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row A17, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row A18, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row A2, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row A3, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row A4, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row A5, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row A6, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row A7, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row A8, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row A9, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row B1, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row B10, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row B11, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row B12, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row B13, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row B14, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row B15, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row B16, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row B2, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row B3, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row B4, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row B5, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row B6, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row B7, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row B8, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row B9, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row C1, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row C10, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row C11, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row C12, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row C13, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row C14, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row C15, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row C16, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row C17, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row C18, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row C2, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row C3, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row C4, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row C5, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row C6, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row C7, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row C8, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row C9, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row D1, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row D10, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row D11, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row D12, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row D13, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row D14, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row D15, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row D2, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row D3, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row D4, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row D5, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row D6, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row D7, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row D8, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row D9, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row E1, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row E10, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row E11, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row E12, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row E2, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row E3, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row E4, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row E5, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row E6, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row E7, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row E8, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row E9, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate has 84 finding(s), so no lane is admitted on its numbers; fix the gate first
    FATAL COVERAGE-LANE LANE-ROW-UNKNOWN row A7 is not in the plan, so nothing can enforce it
    FATAL COVERAGE-LANE LANE-ROW-UNKNOWN row A14 is not in the plan, so nothing can enforce it
    FATAL COVERAGE-LANE LANE-ROW-UNKNOWN row B1 is not in the plan, so nothing can enforce it
    FATAL COVERAGE-LANE LANE-ROW-UNKNOWN row B2 is not in the plan, so nothing can enforce it
    FATAL COVERAGE-LANE LANE-ROW-UNKNOWN row B3 is not in the plan, so nothing can enforce it
    FATAL COVERAGE-LANE LANE-ROW-UNKNOWN row B5 is not in the plan, so nothing can enforce it
    FATAL COVERAGE-LANE LANE-ROW-UNKNOWN row B6 is not in the plan, so nothing can enforce it
    FATAL COVERAGE-LANE LANE-ROW-UNKNOWN row B7 is not in the plan, so nothing can enforce it
    FATAL COVERAGE-LANE LANE-ROW-UNKNOWN row C8 is not in the plan, so nothing can enforce it
    FAIL COVERAGE-LANE lane=fixture-admit refused (LANE-GATE-UNSOUND)
    PROOF OK: exit 36 LANE-GATE-UNSOUND
--- the same, with the override set
    plan:     1 rows from /tmp/repo/checks/fixtures/lane-bar/plan-moved.md
              sha 3e38377e1c98e8c9e6b48a8fc7d1234fbd5eb64df3b79abc8c7c687ce127d82f
    checks:   13 registered (4 plan-facing, 2 machinery, 7 repo standards), 0 serve a row
    tokens:   59 classified
    coverage: 0/1 rows enforced by a landed, invoked check
              1 unenforced, 0 name a symbol instead of a check
    NOTE no claim records under checks/claims; nothing to answer for epoch 731b996f54b8
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports CHECK-ORPHANED: check CHK-BYPASS-SCAN is registered to serve the plan and no row resolves to it
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports CHECK-ORPHANED: check CHK-LEDGER-ADMIT is registered to serve the plan and no row resolves to it
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports CHECK-ORPHANED: check CHK-LOGTEST is registered to serve the plan and no row resolves to it
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports CHECK-ORPHANED: check CHK-STABILITY-GATE is registered to serve the plan and no row resolves to it
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: the plan's content hashes to 3e38377e1c98e8c9e6b48a8fc7d1234fbd5eb64df3b79abc8c7c687ce127d82f and checks/rules.lock records 731b996f54b8994410772570042186cb2d9447b2eb37b948465927d6e6ec2a47; run checks/coverage.py --update-lock in this change
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: row A1 changed since checks/rules.lock; none of its checks changed, and a rule and the checks that enforce it are reviewed together
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row A10, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row A11, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row A12, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row A13, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row A14, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row A15, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row A16, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row A17, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row A18, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row A2, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row A3, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row A4, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row A5, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row A6, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row A7, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row A8, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row A9, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row B1, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row B10, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row B11, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row B12, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row B13, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row B14, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row B15, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row B16, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row B2, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row B3, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row B4, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row B5, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row B6, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row B7, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row B8, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row B9, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row C1, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row C10, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row C11, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row C12, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row C13, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row C14, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row C15, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row C16, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row C17, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row C18, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row C2, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row C3, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row C4, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row C5, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row C6, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row C7, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row C8, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row C9, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row D1, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row D10, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row D11, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row D12, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row D13, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row D14, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row D15, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row D2, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row D3, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row D4, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row D5, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row D6, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row D7, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row D8, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row D9, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row E1, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row E10, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row E11, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row E12, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row E2, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row E3, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row E4, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row E5, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row E6, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row E7, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row E8, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate reports DRIFT: checks/rules.lock records row E9, which the plan no longer contains
    FATAL COVERAGE-LANE LANE-GATE-UNSOUND the gate has 84 finding(s), so no lane is admitted on its numbers; fix the gate first
    FATAL COVERAGE-LANE LANE-ROW-UNKNOWN row A7 is not in the plan, so nothing can enforce it
    FATAL COVERAGE-LANE LANE-ROW-UNKNOWN row A14 is not in the plan, so nothing can enforce it
    FATAL COVERAGE-LANE LANE-ROW-UNKNOWN row B1 is not in the plan, so nothing can enforce it
    FATAL COVERAGE-LANE LANE-ROW-UNKNOWN row B2 is not in the plan, so nothing can enforce it
    FATAL COVERAGE-LANE LANE-ROW-UNKNOWN row B3 is not in the plan, so nothing can enforce it
    FATAL COVERAGE-LANE LANE-ROW-UNKNOWN row B5 is not in the plan, so nothing can enforce it
    FATAL COVERAGE-LANE LANE-ROW-UNKNOWN row B6 is not in the plan, so nothing can enforce it
    FATAL COVERAGE-LANE LANE-ROW-UNKNOWN row B7 is not in the plan, so nothing can enforce it
    FATAL COVERAGE-LANE LANE-ROW-UNKNOWN row C8 is not in the plan, so nothing can enforce it
    FAIL COVERAGE-LANE lane=fixture-admit refused (LANE-GATE-UNSOUND)
    PROOF OK: exit 36 LANE-GATE-UNSOUND
    PROOF OK: an unsound gate never prints PRE-RULES

== the two bars are not the same bar
--- --lane with --min-coverage
    FATAL COVERAGE-LANE --lane cannot be combined with --update-lock or --min-coverage: the lane bar judges one manifest against the runnable rows, and the global number is not that judgement
    PROOF OK: exit 20 -
--- --allow-pre-rules with no --lane
    FATAL COVERAGE-LANE --allow-pre-rules means nothing without --lane
    PROOF OK: exit 20 -

== the admitted lane, last
--- a lane whose declared rows are all enforced
    plan:     79 rows from https://raw.githubusercontent.com/moos-labs/gsi-boot-review/45a62d464ee4741724d57874a2125150432bf85d/RULES.md
              sha 731b996f54b8994410772570042186cb2d9447b2eb37b948465927d6e6ec2a47
    checks:   13 registered (4 plan-facing, 2 machinery, 7 repo standards), 4 serve a row
    tokens:   59 classified
    coverage: 9/79 rows enforced by a landed, invoked check
              60 unenforced, 10 name a symbol instead of a check
    NOTE no claim records under checks/claims; nothing to answer for epoch 731b996f54b8
    lane:     fixture-admit (/tmp/repo/checks/fixtures/lane-bar/admit.yml)
    rows:     9 declared, all enforced by a landed, invoked check
    PASS COVERAGE-LANE lane=fixture-admit admitted: every row it declares is enforced
    PROOF OK: exit 0 -
    PROOF OK: the lane is admitted by name
    PROOF OK: and it says how many rows

== the global gate is unchanged by any of this
--- checks/coverage.py with no arguments
    plan:     79 rows from https://raw.githubusercontent.com/moos-labs/gsi-boot-review/45a62d464ee4741724d57874a2125150432bf85d/RULES.md
              sha 731b996f54b8994410772570042186cb2d9447b2eb37b948465927d6e6ec2a47
    checks:   13 registered (4 plan-facing, 2 machinery, 7 repo standards), 4 serve a row
    tokens:   59 classified
    coverage: 9/79 rows enforced by a landed, invoked check
              60 unenforced, 10 name a symbol instead of a check
    NOTE no claim records under checks/claims; nothing to answer for epoch 731b996f54b8
    PASS: every row is accounted for, every check serves a row or is declared, every check is invoked, every claim answers a probe issued after it, nothing moved since the lock
    PROOF OK: exit 0, 9/79, PASS

47/47 checks behaved
```
