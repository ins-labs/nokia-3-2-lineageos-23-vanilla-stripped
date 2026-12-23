# checks/ - the rules that hold without anyone remembering them

A rule that lives in a person's head holds until that person is tired. The plan
(`moos-labs/gsi-boot-review`, `RULES.md`) already says, for each of its 79 rules, what enforces
it. This directory turns that column into something that runs, and reports the difference as one
number:

```
coverage: 0/79 rows enforced by a landed, invoked check
```

That is the whole idea. Everything below is how the number is produced and what the gate refuses
to let slide while producing it.

| File | What it is |
| --- | --- |
| `coverage.py` | the gate: reads the plan, reads this repository, reports coverage and fails on anything inconsistent |
| `rules.lock` | the plan's `RULES.md` pinned by commit SHA, plus the hash of every row and every check as of the last agreement |
| `tokens.yml` | what each of the plan's 59 enforcement names actually is: a runnable check, a symbol, or a check that is not landed here |
| `registry.yml` | the checks this repository has: command, what it decides, who runs it |
| `lanes/` | one manifest per lane, and one per variant of a matrix lane: the plan rows that lane's own steps rely on, which is what the lane bar admits it on |
| `admit_variants.sh` | runs the lane bar for each named variant of a matrix, on that variant's own manifest |
| `check_*.py` | one executable per check, each runnable on its own |
| `claims/` | the epoch and probe record: what a party believed, what it was asked, what it answered |
| `fixtures/proof.sh` | makes the gate fail on purpose, ten times, and shows it passing |
| `fixtures/proof_lane_bar.sh` | makes the lane bar refuse, one way at a time, and shows a lane admitted |

## The three buckets

The plan says `check: <name>` for 60 of its 79 rows, but not every name is a check. Each name is
classified in `tokens.yml`:

| kind | meaning | counts as coverage |
| --- | --- | --- |
| `runnable` | resolves to a check in `registry.yml` that this repository runs and something invokes | yes |
| `not-a-check` | a field, function or code symbol (`ack_latency_s`, `alive()`, `ctxverify main()`) | no, reported separately |
| `not-landed` | the name of a check that is not in this repository yet | no, the row is UNENFORCED |

A name that is not in `tokens.yml` fails the gate as `TOKEN_UNCLASSIFIED`. The gate will not
bucket something it has not been told about, because a silent fourth bucket is how a coverage
number starts lying.

## What the gate fails on

| Exit | Name | When |
| --- | --- | --- |
| 0 | - | every row accounted for, every check serving or declared, every check invoked, every claim answering a probe issued after it, nothing moved since the lock |
| 10 | RULE-WITHOUT-CHECK | a row names no check at all and is not declared UNENFORCED |
| 11 | CHECK-ORPHANED | a check registered to serve the plan that no row resolves to |
| 12 | CHECK-NOT-INVOKED | a registered check that nothing runs |
| 13 | DRIFT | the plan, a row or a check moved since the lock |
| 14 | RULES_STALE | a claim, or the announce before it, cites an epoch that is not the lock's |
| 15 | PROBE_UNANSWERED | a claim has no answer, or the challenge was issued before the party committed to working |
| 16 | PROBE_STALE | an answer does not match the challenge: wrong nonce, rule, rule hash, epoch or check id |
| 17 | TOKEN_UNCLASSIFIED | an enforcement name the gate has not been told how to classify |
| 20 | CONFIG | the gate could not read its inputs: missing lock, unparseable registry, a check command that is not a file, a malformed claim record |

When more than one condition fails, every finding is printed and the exit code is the lowest of
the failing ones in the order 20, 17, 10, 11, 12, 13, 14, 15, 16. One number names the first
thing to fix. 17 comes first among the semantic codes because an unclassified name is why the
conditions downstream of it fire, so the exit code names the cause rather than the symptom.

## Coverage is reported, not gated

The build fails on inconsistency, not on incompleteness. The plan already declares which rules
have no check, and failing the build for the state the plan describes on purpose would make the
build red for as long as the work takes, which is how a gate stops being read. The number is
printed on every run and written to `UNENFORCED.md`.

`--min-coverage N` exits 1 below N percent. It is the global number as a threshold and nothing
more; it is not a lane's admission.

## The lane bar: a lane is admitted on its own rows

The ruling is "lane allowed when its step rows are enforced, not 79/79". The global number says
how much of the plan is enforced; it does not say whether one lane may start. So each lane
declares the rows its own steps rely on, and the bar judges that claim:

```yaml
# checks/lanes/<lane>.yml
lane: gsi-boot-test-control
rows:
  - A7
  - A8
  - A9
```

The shape is two required keys and one optional one: `lane`, the lane's name, `rows`, one flat
list of plan row ids, and `gaps`, a list of the steps whose reliance the plan has no row for. No
inheritance, no groups, no wildcards, and no other key: a key nothing reads cannot be part of a
claim. `#` comments are stripped, so each row can carry its rule text beside it.

`gaps` is where a step whose reliance the plan does not name is written down instead of being
guessed into `rows`. One line per step, saying which step, what it claims, and what is missing.
A guessed row is worse than a named gap, because it looks like coverage. A manifest with
`gaps: []` says out loud that every step's reliance is a row above it.

```
checks/coverage.py --lane checks/lanes/<lane>.yml
```

Exit 0 means every declared row is in the runnable bucket: a landed check, registered, and invoked
by something. Anything else is refused, and every unenforced row is printed with its rule text and
the reason it is not enforced:

| Exit | Name | When |
| --- | --- | --- |
| 30 | LANE-MANIFEST-EMPTY | the manifest declares no rows: an empty file, or `rows: []` |
| 31 | LANE-MANIFEST-MALFORMED | not `lane:` plus one `rows:` list, a key nothing reads, or an item that is not a row id |
| 32 | LANE-ROW-UNKNOWN | a declared row is not in the plan |
| 33 | LANE-ROW-DUPLICATE | a row is declared twice |
| 34 | LANE-ROW-UNENFORCED | a declared row has no landed, invoked check: the plan declares it UNENFORCED, its check is not landed, or its enforcement cell names a symbol |
| 35 | LANE-MANIFEST-MISSING | there is no manifest at that path |
| 36 | LANE-GATE-UNSOUND | the gate itself has findings, so there is no number to admit a lane on |
| 37 | LANE-OVERRIDE-UNATTRIBUTED | `--allow-pre-rules` was set with no reason |
| 38 | LANE-STEP-GAP | a step's reliance has no plan row, and the manifest's `gaps` says so |

A lane is refused on the lowest of those numbers, so one number names the first thing to fix.
These codes are above 30 on purpose: a lane refusal is never one of the gate's conditions.

### The override

```
checks/coverage.py --lane checks/lanes/<lane>.yml \
  --allow-pre-rules --allow-pre-rules-reason "why this lane goes first"
```

It waives `LANE-ROW-UNENFORCED` only, and only with a reason. The run prints `PRE-RULES` with the
actor, the run id, the reason and every row it went past, and writes the same list into the job's
step summary, and the flag's value with the reason as it was read at that moment. It cannot waive
a missing or malformed manifest, a row that is not in the plan, a declared gap, or a gate that is
failing: those are refusals to fix, not rows to go past. A bare switch that admits a lane without
saying what it skipped is the thing this bar replaces.

The lane workflow's admission job runs the bar before any lane step. In
`.github/workflows/boot-test.yml` that is the `admission` job, and `boot` needs it, so the lane
cannot start without it.

### A matrix gets one manifest per variant

A workflow that boots a matrix of variants cannot be admitted on one shared manifest: the shared
list would be the union of what every variant needs, so each variant would be admitted on rows it
does not use and refused on rows another variant needs, and neither would mean anything. So each
variant gets its own file, `checks/lanes/harness-<variant>.yml`, derived from that variant's own
steps.

`checks/admit_variants.sh` runs the bar for named variants and is what the workflow calls:

```
checks/admit_variants.sh [--lanes-dir DIR] VARIANT [VARIANT...]
```

It refuses a variant with no manifest instead of falling back to a neighbour's, refuses a variant
name that is not a name (it becomes a path), and exits with the first refusal's code, so the log
shows the same number the bar chose. In `.github/workflows/harness.yml` the `admission` job is a
matrix over the same `plan` output the `boot` job consumes, one leg per variant, and `boot` needs
it. A `stage=strip` dispatch boots nothing, so it admits nothing.

The override there is the same one, with the same limits, read from the repository variables
`HARNESS_ALLOW_PRE_RULES` and `HARNESS_ALLOW_PRE_RULES_REASON`: that workflow is at the 25-input
`workflow_dispatch` limit, so a per-dispatch input would mean deleting one of the experiment's
own.

## Run it

```
checks/coverage.py                    # the gate, against the real plan
checks/coverage.py --update-lock      # re-agree: rewrite rules.lock from the current tree
checks/coverage.py --rules-file P     # read the plan from P instead of the lock's source
checks/coverage.py --min-coverage 100 # fail below 100 percent on the global number
checks/coverage.py --lane M           # admit one lane on the rows M declares, or refuse it
checks/admit_variants.sh control      # admit the harness's control variant on its own manifest
checks/check_vendor_rc_exists.py      # one check, on its own
checks/fixtures/proof.sh              # make the gate fail on purpose, ten times
checks/fixtures/proof_lane_bar.sh     # make the lane bar refuse, six ways, then admit a lane
checks/fixtures/proof_harness_admission.sh  # refuse each variant class, then admit one, no boot after a refusal
```

Every check exits 0 when its rule holds, non-zero with named `FAIL`/`FATAL` lines otherwise, and
2 or 20 when the check itself cannot run. A check reads the tree and never writes to it.

## Landing a check for a plan row

The only way coverage goes up:

1. Write `checks/check_<something>.py`, `chmod +x` it, and give it a stable id.
2. Register it in `registry.yml` with `serves: plan` and every place that invokes it.
3. Add a step to `.github/workflows/rule-enforcement.yml` that runs it. Without that step the
   gate fails on 12: a check nobody runs is not coverage.
4. Change the plan token it enforces from `not-landed` to `runnable` in `tokens.yml`, naming the
   check id. That is the edit that moves the number.
5. `checks/coverage.py --update-lock` and commit the lock with the rest.

## The epoch, in one paragraph

`rules.lock` records `rules_sha`, the hash of the plan's `RULES.md` as it was read. That value is
the epoch. A party publishes the epoch it believes current before it starts a unit, the verifier
challenges it afterwards with a row id and a nonce of its choosing, and the claim is accepted only
if the answer carries the current rule's text hash and the id of the check that enforces it.
`checks/check_context_epoch.py` decides that, and `coverage.py` runs it, so one command covers
everything. See `claims/README.md` for the record format and for what a passing probe does and
does not prove.

## The registry is a small YAML subset

`coverage.py` runs on a stock runner with the standard library only, so it parses its own YAML:
nested maps, lists of maps, lists of scalars, inline `[a, b]` lists, quoted and plain scalars,
`#` comments. Anything else is a parse error with a line number, never a guess. Do not add
anchors, multi-line scalars or flow maps to `registry.yml`, `tokens.yml` or
`rules.lock`.

## What this does not do

- It does not check that a check is any good. A check that always exits 0 satisfies every
  condition here. The gate covers the mapping; the checks are short enough to read.
- It does not decide what the rules are. The plan does.
- It honours the plan's `UNENFORCED` and "code not landed" annotations on trust.
- It cannot tell a rule that was reviewed from a rule that was re-hashed.
- A passing probe is not proof of compliance. It proves the party could read current state when
  it answered, and that a stale copy of the tree could not have produced the answer. It does not
  prove the party used that state while it worked, and it does not prove the work is correct.
