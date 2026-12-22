# The owner's edits that turn A8 and B4 from symbols into enforced rows

These are the central edits, in one place, with the exact lines. They are not in a patch because
they touch `checks/tokens.yml`, `checks/registry.yml` and `checks/fixtures/proof_lane_bar.sh`,
which are the owner's to change: two agents editing one registry at the same time is how a
mapping goes silently wrong.

The check code, its fixtures and its proof are in this branch's commit, and they move coverage by
nothing on their own: with the commit and without these edits the gate still says 11/79 and the
control lane still refuses A8 and B4. Coverage and the lane move only on edits 1 and 2 plus the
lock.

Written against `e8bad874`, the head that merged A9 and A12. Every edit below was applied in a
scratch clone of that head plus this commit, and the numbers at the bottom are from that run, not
a prediction.

## 1. `checks/tokens.yml`: `config_sha` becomes the check that binds it

Replace:

```yaml
  - token: config_sha
    kind: not-a-check
    why: a hash field compared against the dispatched inputs, not an executable
```

with:

```yaml
  - token: config_sha
    kind: runnable
    check: CHK-LEDGER-ADMIT
    why: not an executable itself, but DEF-3 defines the hash it holds and CHK-LEDGER-ADMIT recomputes it from the config map
```

The `why:` line is one line on purpose: `coverage.py` parses a small YAML subset, and a value
continued on the next line is a parse error, exit 20 (`FATAL COVERAGE-INPUT ... unexpected
indentation`), not a long string. I found that by writing it the other way first.

Row A8's only token is `config_sha`, so A8 moves from symbol-only to runnable, enforced by
CHK-LEDGER-ADMIT.

What that does and does not make true. The check recomputes the hash from the config map the row
is admitted on and refuses a row whose recorded string is not that hash, so a lane can no longer
claim the pin by typing a string. Since the second pass on 2026-12-22 it also binds the map to the
dispatch itself: DEF-3's included side is a closed vocabulary, so a key outside it is refused, and
every QEMU value DEF-3 lists is read out of the argv `scripts/vm.sh` writes to
`$OUT/qemu-cmdline.txt` one line before QEMU starts and compared with the map. A row with no such
record is refused rather than admitted on its own word, and a DEF-3 category no artefact records
today (harness commit and stage, image digest, capture size, doom timings, the `guest.` families)
is refused by name when the map carries it. That last part is A8's `ramfb 1280x800` half: the argv
proves the ramfb device, and nothing in the lane records the capture size.

## 2. `checks/tokens.yml`: `alive()` becomes the check that decides it

Replace:

```yaml
  - token: alive()
    kind: not-a-check
    why: a function inside the log agent, not an executable file
```

with:

```yaml
  - token: alive()
    kind: runnable
    check: CHK-LOGTEST
    why: the design's function, decided from the lane's artefacts by CHK-LOGTEST (age >15 s in cycle, >60 s at a cycle start)
```

Row B4's only token is `alive()`, so B4 moves to runnable, enforced by CHK-LOGTEST.

The objection this overrides is written into `checks/fragments/logtest.yml`: "That classification
is still true of the function, so B4 stays symbol-only unless the owner decides the row's token
should name a check instead." The owner is deciding it. What makes the decision honest rather than
a reclassification for the number's sake: the function is B4's specification, and every clause
the row states is now decided from the lane's artefacts, including section 15.3.1's cycle-entry
gate that the check did not decide before. The one clause that is not decidable from artefacts is
the forwarder's 10 s cadence itself, and the fragment says so. If the owner would rather not have
a `runnable` entry whose token is a function name, the alternative is the plan's cell changing to
name a check, which moves the epoch and needs a relock on the plan side. Both routes end with B4
enforced by CHK-LOGTEST; only one of them is a tokens.yml line.

## 3. `checks/registry.yml`: two `what:` lines

`what:` is not in the lock (the lock pins each check's file digest, not its description), so these
are documentation. They are worth changing because the registry is where a reader learns what a
check decides.

Under `CHK-LEDGER-ADMIT`, replace:

```yaml
    what: a proposed ledger entry differs from its parent in exactly its named variable and its config_sha is not already in the ledger
```

with:

```yaml
    what: a proposed ledger entry differs from its parent in exactly its named variable, its config_sha is the DEF-3 hash of the config map it admits, that map carries only DEF-3's included keys, and each of them is the value the lane's own QEMU argv record shows was dispatched
```

Under `CHK-LOGTEST`, replace:

```yaml
    what: all eight log sources were live line by line for the whole attempt, and every countdown cycle left a verdict that holds
```

with:

```yaml
    what: all eight log sources were live line by line for the whole attempt, no source was past 60 s of heartbeat age at a cycle start, and every countdown cycle left a verdict that holds
```

## 4. `checks/fixtures/lane-bar/symbol-only.yml`: replace its rows

The fixture is `rows: [A8, B4]`, and both stop being symbols with edits 1 and 2, so the case would
stop refusing and the suite would go red for the right reason.

Replace the whole file with:

```yaml
lane: fixture-symbol-only
rows:
  - C9
  - C13
```

Why those two: C9's enforcement cell is `check: ack_latency_s` and C13's is `check:
clock_offset_ms`. Both are fields of a record (the verdict's measured ack latency, the preflight's
measured clock offset), both are still classified `not-a-check` in `tokens.yml`, and neither is
touched by DEF-3 or by B4, so the fixture keeps testing "a symbol is named as a symbol" instead of
following this change around. Any other symbol row would do; these two have no check anywhere
near them, so they are the least likely to move next.

## 5. `checks/fixtures/proof_lane_bar.sh`: five hunks

The suite pins the refusals, the override and the coverage number, so it moves in the same commit.
On `e8bad874` it already pins 11/79 and expects the control lane to refuse exactly A8 and B4; both
of those assertions stop being true.

Replace:

```bash
expect "a symbol is named as a symbol" 'it names `config_sha`, a field, function or symbol rather than a check'
expect "a symbol is named as a symbol (2)" 'it names `alive()`, a field, function or symbol rather than a check'
```

with:

```bash
expect "a symbol is named as a symbol" 'it names `ack_latency_s`, a field, function or symbol rather than a check'
expect "a symbol is named as a symbol (2)" 'it names `clock_offset_ms`, a field, function or symbol rather than a check'
```

Replace:

```bash
run_case "the control lane manifest"         34 LANE-ROW-UNENFORCED    --lane checks/lanes/gsi-boot-test-control.yml
expect "A8 is named"  'row A8 is not enforced'
expect "B4 is named"  'row B4 is not enforced'
total=$((total + 1))
if [ "$(printf '%s\n' "$out" | grep -c 'FATAL COVERAGE-LANE LANE-ROW-UNENFORCED')" = "2" ]; then
  echo "    PROOF OK: exactly the two rows this lane needs and does not have"
else
  echo "    PROOF FAIL: expected exactly 2 unenforced rows"
  fails=$((fails + 1))
fi
```

with:

```bash
run_case "the control lane manifest"         0 -    --lane checks/lanes/gsi-boot-test-control.yml
expect "the lane is admitted by name" 'PASS COVERAGE-LANE lane=gsi-boot-test-control admitted'
expect "and it says how many rows" 'rows:     13 declared, all enforced by a landed, invoked check'
refute "A8 is no longer a refusal" 'row A8 is not enforced'
refute "B4 is no longer a refusal" 'row B4 is not enforced'
```

This is the case the whole bar was built for, so it should now be the admission rather than the
refusal, and the two `refute` lines are what fail if a later edit puts either row back.

The override case has to move, because the override exists to go past unenforced rows and the
control lane no longer has any: on a fully enforced lane `--allow-pre-rules` is a no-op and no
`PRE-RULES` line is printed, so the case would pass nothing and fail its own assertions. Give it a
lane that still has a row to go past. Replace, in the case at the top of the override section:

```bash
run_case "override with no reason"           37 LANE-OVERRIDE-UNATTRIBUTED --lane checks/lanes/gsi-boot-test-control.yml --allow-pre-rules
```

with:

```bash
run_case "override with no reason"           37 LANE-OVERRIDE-UNATTRIBUTED --lane "$cases/unenforced-declared.yml" --allow-pre-rules
```

and in the stamped override below it, replace:

```bash
echo "--- override with a reason, on the real control lane"
```

with:

```bash
echo "--- override with a reason, on a lane that still has a row to go past"
```

replace:

```bash
out=$( cd "$repo" && python3 checks/coverage.py --lane checks/lanes/gsi-boot-test-control.yml \
        --allow-pre-rules --allow-pre-rules-reason "proof: showing the stamped override" 2>&1 )
```

with:

```bash
out=$( cd "$repo" && python3 checks/coverage.py --lane "$cases/unenforced-declared.yml" \
        --allow-pre-rules --allow-pre-rules-reason "proof: showing the stamped override" 2>&1 )
```

replace:

```bash
elif ! printf '%s' "$out" | grep -q '^PRE-RULES lane=gsi-boot-test-control actor=proof run=0000 attempt=1'; then
```

with:

```bash
elif ! printf '%s' "$out" | grep -q '^PRE-RULES lane=fixture-unenforced-declared actor=proof run=0000 attempt=1'; then
```

and replace:

```bash
for row in A8 B4; do
```

with:

```bash
for row in A1; do
```

Last, the coverage pin. Replace:

```bash
if [ "$rc" = 0 ] && printf '%s' "$out" | grep -q 'coverage: 11/79 rows enforced' \
   && printf '%s' "$out" | grep -q '^PASS: '; then
  echo "    PROOF OK: exit 0, 11/79, PASS"
else
  echo "    PROOF FAIL: the global gate no longer prints 11/79 and PASS at exit 0"
```

with:

```bash
if [ "$rc" = 0 ] && printf '%s' "$out" | grep -q 'coverage: 13/79 rows enforced' \
   && printf '%s' "$out" | grep -q '^PASS: '; then
  echo "    PROOF OK: exit 0, 13/79, PASS"
else
  echo "    PROOF FAIL: the global gate no longer prints 13/79 and PASS at exit 0"
```

## 6. Then the lock, and the files it rewrites

```bash
checks/coverage.py --update-lock     # moves rules.lock: rows A8 and B4, rules_sha unchanged
checks/coverage.py                   # must print coverage: 13/79 and PASS
```

Commit `checks/rules.lock` and `UNENFORCED.md` with the rest. `UNENFORCED.md` is rewritten by
every gate run, and `.github/workflows/rule-enforcement.yml` fails the build when the committed
copy differs from what the gate writes, so a stale one is a red build.

`checks/fixtures/PROOF-lane-bar.md` is a transcript with the outputs pasted in, so it goes stale
on the same commit: re-run `checks/fixtures/proof_lane_bar.sh` and replace its code block with the
new output, including the "11/79" mentions and the now-admitted control lane.

## What the scratch clone showed, with all six edits applied to `e8bad874` plus this commit

```
coverage: 13/79 rows enforced by a landed, invoked check
          58 unenforced, 8 name a symbol instead of a check
PASS: every row is accounted for, every check serves a row or is declared, every check is
invoked, every claim answers a probe issued after it, nothing moved since the lock
```

The control lane, on the real manifest, for the first time:

```
lane:     gsi-boot-test-control (checks/lanes/gsi-boot-test-control.yml)
rows:     13 declared, all enforced by a landed, invoked check
PASS COVERAGE-LANE lane=gsi-boot-test-control admitted: every row it declares is enforced
```

The suites, run in that clone after the edits:

```
proof.sh                     proof: 12 scenarios, 0 unexpected
proof_bypass_and_probe.sh    proof: 13 scenarios, 0 unexpected
proof_ledger_admit.sh        21/21 cases behaved
proof_stability_gate.sh      12/12 scenarios behaved
proof_lane_bar.sh            40/40 checks behaved
```

`proof_lane_bar.sh` reports 40 rather than 41 because the control-lane case makes five assertions
where it made six, and the override case names one row where it named two.

## One thing I did not change, and why

The plan's own text still says "code not landed" in A7's and A14's enforcement cells, even though
both rows are enforced. That is why `UNENFORCED.md` says "60 rows are unenforced" while the gate's
buckets sum to 58: the writer counts those two rows twice, once in their bucket and once under
`annotated`. It is a pre-existing two-row overcount, not something these edits cause. Fixing it
means Moos editing two cells in RULES.md, which moves the epoch; worth mentioning the next time
the plan is touched, not worth a relock on its own.
