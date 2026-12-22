# checks/claims/ - who believed what, and when they proved it

A claim is a party saying "this unit of work was done against the plan as it stands now". The
gate does not take that on trust. It requires three records, written in this order, by two
different parties, and it reads them as one file per role per cycle:

```
checks/claims/<unit>/01.announce.yml    the party publishes the rules_sha it believes current,
                                        before it starts the unit
checks/claims/<unit>/01.probe.yml       the verifier picks a rule id and a nonce, after that
                                        announce
checks/claims/<unit>/01.answer.yml      the party answers: the rule's text hash and the id of
                                        the check that enforces that rule
checks/claims/<unit>/01.claim.yml       the claim, citing the epoch and the nonce it answered
```

`<unit>` is one unit of work. Cycles are two digits from `01`, contiguous. A unit that runs
again adds `02.` files, and its probe has to be issued after the previous claim, so an old
answer cannot be replayed.

## Why the answer cannot be prepared in advance

The verifier chooses the rule and the nonce after the party has announced the epoch it is
working against. The answer has to carry the hash of that rule's text as the plan has it and the
id of the check the registry maps to that rule. Both move when the rule moves, and the check id
is the part that is easy to forget: a party holding an old copy of the tree can produce neither
value for a rule that changed after it started.

## What the gate refuses

| Exit | Name | When |
| --- | --- | --- |
| 14 | RULES_STALE | the claim, or the announce before it, cites a `rules_sha` that is not the lock's and never was; or a unit claims with no announce at all |
| 15 | PROBE_UNANSWERED | no probe, no answer, a probe issued before the announce or before the previous claim, an answer written before its probe, a claim made before its answer, an answer from a different party, a challenge on a row that no check enforces yet, or a pending unit that has sat unanswered past `--probe-window-minutes` (default 60) |
| 16 | PROBE_STALE | an answer exists but is for a different nonce, rule, epoch or rule text hash, or names a check that the registry does not map to that rule; or a nonce is reused |

All three stop the unit. None of them is a warning.

## History is not a finding

The lock records the epochs it has been through (`epochs:`, newest first). A unit whose **latest**
cycle carries a claim citing one of them was judged when it was made, and the check reports it on
a NOTE line as ARCHIVED instead of failing it. Without that, publishing a new revision of the plan
would turn every record ever written into a finding, and the only route back to a green gate would
be deleting the history - which is the one thing a record of who believed what must never reward.

A unit that has announced and not yet claimed is **not** archived, even when it announced under a
past epoch. It is still open, so it still has to be probed and answered against the current one;
the epoch moving is exactly the event that makes its announce stale. An epoch the lock has never
been at is not history either: a claim citing one is RULES_STALE, because it is a claim about a
revision nobody agreed to.

## The limit, stated plainly

A probe proves the party could read current state at the moment it answered. It does not prove
the party used that state while it worked, and it does not prove the work is correct. What it
does prove is that a stale copy of the plan cannot produce a valid answer, because the answer
depends on content that changed. Treat a passing claim as "this party was not working from a
stale plan", not as "this party complied".

## Claims are possible now, and the first one is waiting on a probe

At the epoch this lock pins, 27 of the plan's 80 rows are enforced by a check that exists in this
repository (`checks/coverage.py`, `UNENFORCED.md`). The probe asks for the id of the check that
enforces a row, so those 27 rows can be answered for. The first unit ran under the previous epoch
and is now history:

```
checks/claims/lane-51008077763/01.claim.yml      claimed 2026-12-22T09:1xZ, epoch f1eae4f9...
```

It is ARCHIVED: it was answered against the plan as it stood then, and the plan has since
published a new revision (`9fd93ef7`, 80 rows, A14's disclaimer removed and C19 added). The next
unit announces against the current epoch and is probed after that. A unit that announces and is
not probed within the window is a failure by design (PROBE_UNANSWERED, exit 15): an announcement
nobody checked is not evidence, and the gate says so instead of quietly passing it.

The first cycle is complete: probed on A9 with nonce `7f3a91c2`, answered with that rule's text
hash and `CHK-PHASE-DOOM`, claimed at 08:51:20Z. `checks/check_context_epoch.py` reads
`NOTE 1 claim(s) in 1 unit(s) hold against epoch f1eae4f9a41d`. What it proves is narrow and worth
keeping narrow: this party could read current state at the moment it answered, and a stale copy of
the plan or the mapping could not have produced that answer.

While no claim record exists, `checks/coverage.py` prints
`NOTE no claim records under checks/claims; nothing to answer for` and carries on, as before.

`checks/fixtures/proof.sh` builds a claim record in a scratch copy of the repository, against a
plan it controls, and breaks it five ways to show each failure. That is where the record format
is exercised today.

## The transport

The gate reads this directory from the working tree. Where the files come from is a deployment
choice: a directory per unit is what the gate requires, and whether each party writes its own
files on its own branch, its own directory, or its own artifact and something later merges them
is outside the gate. The ordering is enforced from the timestamps and the cycle numbers in the
record, not from git.
