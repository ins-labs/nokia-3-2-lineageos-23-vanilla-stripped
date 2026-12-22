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
| `check_*.py` | one executable per check, each runnable on its own |
| `claims/` | the epoch and probe record: what a party believed, what it was asked, what it answered |
| `fixtures/proof.sh` | makes the gate fail on purpose, ten times, and shows it passing |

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

Where the plan's own rule applies ("UNENFORCED count must reach zero before any lane starts"),
use `--min-coverage N`: the gate then exits 1 below N percent. That is the lane-start gate, and
it belongs to whoever starts the lane, not to every push.

## Run it

```
checks/coverage.py                    # the gate, against the real plan
checks/coverage.py --update-lock      # re-agree: rewrite rules.lock from the current tree
checks/coverage.py --rules-file P     # read the plan from P instead of the lock's source
checks/coverage.py --min-coverage 100 # fail below 100 percent, for a lane start
checks/check_vendor_rc_exists.py      # one check, on its own
checks/fixtures/proof.sh              # make the gate fail on purpose, ten times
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
