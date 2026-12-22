#!/usr/bin/env python3
"""CHK-CONTEXT-EPOCH: a claim cites the current epoch and answers a fresh probe.

What it reads:

    checks/rules.lock           rules_sha (the epoch) and, per row, the rule text hash and the
                                checks that enforce it
    checks/claims/<unit>/NN.*   the announce, the probe, the answer and the claim

and what it requires of every claim:

  1. the claim cites `rules_epoch` equal to the lock's `rules_sha`, and so does the announce the
     party published before it started. Otherwise: FAIL RULES_STALE.
  2. a probe was issued by the verifier after that announce and after the previous claim in the
     unit, and the party answered it. Otherwise: FAIL PROBE_UNANSWERED.
  3. the answer is for that nonce, from the current epoch, about the rule that was chosen, and
     carries that rule's text hash and the id of the check that enforces that rule. Otherwise:
     FAIL PROBE_STALE.
  4. both of those values are recomputed here, from the plan and the registry as they are now,
     and the answer has to agree with the recomputation - not with the copy the lock recorded at
     the last agreement. An answer that is internally consistent but was computed from a
     superseded revision (the rule's text hash, or the check id, is the one the lock recorded
     before the plan or the mapping moved) fails as PROBE_SUPERSEDED. That is the case a naive
     check misses: comparing the answer to the lock's stored hash passes, because the lock is
     the stale copy the answer was computed from.

Why the answer cannot be prepared in advance: the verifier picks the rule and the nonce after
the party has announced the epoch it is working against, and both values the answer has to carry
(the rule's text hash, the id of the check that enforces it) move when the rule moves or when
the check that enforces it moves. A party holding an old copy of the tree can produce neither
value for the current revision.

One exception, and it is about history rather than about claims. The lock records the epochs it
has been through (`epochs:`, newest first). A unit whose LATEST cycle carries a claim citing one
of them was judged when it was made: it is reported as ARCHIVED on a NOTE line and nothing else
about it is judged. Without that, publishing a new revision of the plan turns every record ever
written into a finding, and the only way to a green gate would be to delete the history - which
is the one thing a record of who believed what must never reward. A unit that has announced and
not yet claimed is NOT archived, even when it announced under a past epoch: it is still open, so
it still has to be probed and answered against the current one.

What it does not prove: that the party used current state while it worked. It proves the party
could read current state at the moment it answered, and that a stale copy of the plan or of the
mapping could not have produced the answer. A passing claim means "this party was not working
from a stale plan", not "this party complied", and not "the work is correct".

Exit 0 when every claim holds, or when there is nothing to check. 14 RULES_STALE, 15
PROBE_UNANSWERED, 16 PROBE_STALE, 18 PROBE_SUPERSEDED, 20 when the check cannot read its inputs.
"""
import argparse
import hashlib
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from coverage import (  # noqa: E402  (same directory, one YAML subset and one plan parser)
    REGISTRY,
    TOKENS,
    YamlError,
    classify,
    digest,
    load_source,
    parse_plan,
    parse_yaml,
)

ID = "CHK-CONTEXT-EPOCH"
LOCK = "checks/rules.lock"
CLAIMS = "checks/claims"
TIMEFMT = "%Y-%m-%dT%H:%M:%SZ"
RECORD = re.compile(r"^(\d+)\.(announce|probe|answer|claim)\.yml$")

EXIT_OK = 0
EXIT_RULES_STALE = 14
EXIT_PROBE_UNANSWERED = 15
EXIT_PROBE_STALE = 16
EXIT_PROBE_SUPERSEDED = 18
EXIT_CONFIG = 20


class Findings:
    def __init__(self):
        self.lines = []

    def fail(self, code, name, reason):
        self.lines.append((code, f"FAIL {name} {reason}"))

    def note(self, text):
        self.lines.append((EXIT_OK, f"NOTE {text}"))

    def codes(self):
        return sorted({c for c, _ in self.lines if c != EXIT_OK})

    def exit_code(self):
        # PROBE_SUPERSEDED ahead of PROBE_STALE: it is the more specific cause. An answer that
        # matches the superseded revision is stale too, and the code should name why.
        for code in (EXIT_RULES_STALE, EXIT_PROBE_UNANSWERED, EXIT_PROBE_SUPERSEDED,
                     EXIT_PROBE_STALE):
            if code in self.codes():
                return code
        return EXIT_CONFIG if EXIT_CONFIG in self.codes() else EXIT_OK


def parse_time(value, where, findings):
    if not isinstance(value, str) or not value.strip():
        findings.fail(EXIT_CONFIG, "CONFIG", f"{where}: no timestamp")
        return None
    try:
        return datetime.strptime(value.strip(), TIMEFMT).replace(tzinfo=timezone.utc)
    except ValueError:
        findings.fail(EXIT_CONFIG, "CONFIG", f"{where}: {value!r} is not YYYY-MM-DDTHH:MM:SSZ")
        return None


def superseded_match(superseded, rule, sha):
    """Which superseded revision, if any, holds this rule at this text hash."""
    for where, rid, value in superseded:
        if rid == rule and value == sha:
            return where
    return None


def main(argv):
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("--root", default=None)
    ap.add_argument("--now", default=None)
    ap.add_argument("--rules-file", default=None)
    ap.add_argument("--previous-plan", action="append", default=[])
    ap.add_argument("--probe-window-minutes", type=int, default=60)
    ap.add_argument("-h", "--help", action="store_true")
    args, unknown = ap.parse_known_args(argv)
    if args.help:
        print(__doc__)
        return EXIT_OK
    if unknown:
        print(f"FAIL CONFIG unknown argument(s): {' '.join(unknown)}")
        return EXIT_CONFIG

    root = Path(args.root).resolve() if args.root else Path(__file__).resolve().parent.parent
    findings = Findings()

    lock_path = root / LOCK
    if not lock_path.is_file():
        print(f"FAIL CONFIG {LOCK} is missing, so there is no epoch to check against")
        return EXIT_CONFIG
    try:
        lock = parse_yaml(lock_path.read_text(encoding="utf-8"), LOCK)
    except YamlError as exc:
        print(f"FAIL CONFIG {exc}")
        return EXIT_CONFIG
    epoch = (lock.get("rules_sha") or "").strip()
    # Epochs the lock has passed through. A unit claimed under one of them was judged then.
    archived_epochs = {str(e).strip() for e in (lock.get("epochs") or [])
                       if str(e).strip() and str(e).strip() != epoch}
    if not epoch:
        print(f"FAIL CONFIG {LOCK} has no rules_sha")
        return EXIT_CONFIG
    rows = lock.get("rows") or {}
    if not isinstance(rows, dict):
        print(f"FAIL CONFIG {LOCK} has a malformed rows block")
        return EXIT_CONFIG

    # The current plan and the current mapping, recomputed here rather than read from the lock.
    # The lock is the record of the last agreement; the plan is the thing the answer has to be
    # true about. Comparing the answer to the lock is the naive check this check exists to be
    # stricter than.
    try:
        raw, plan_text, plan_source = load_source(lock, root, args.rules_file)
    except SystemExit as exc:
        print(f"FAIL CONFIG cannot read the plan: {exc}")
        return EXIT_CONFIG
    plan_sha = hashlib.sha256(raw).hexdigest()
    current_rows, errors = parse_plan(plan_text, plan_source)
    if errors:
        for err in errors:
            print(f"FAIL CONFIG {err}")
        return EXIT_CONFIG
    if not current_rows:
        print(f"FAIL CONFIG {plan_source} parsed to zero rows; nothing could be recomputed")
        return EXIT_CONFIG
    for name, path in ((REGISTRY, root / REGISTRY), (TOKENS, root / TOKENS)):
        if not path.is_file():
            print(f"FAIL CONFIG {name} is missing, so the mapping cannot be recomputed")
            return EXIT_CONFIG
    try:
        registry = parse_yaml((root / REGISTRY).read_text(encoding="utf-8"), REGISTRY)
        tokens_doc = parse_yaml((root / TOKENS).read_text(encoding="utf-8"), TOKENS)
    except YamlError as exc:
        print(f"FAIL CONFIG {exc}")
        return EXIT_CONFIG
    if not isinstance(tokens_doc.get("tokens"), list):
        print(f"FAIL CONFIG {TOKENS} has no `tokens:` list")
        return EXIT_CONFIG

    class _Sink:
        """classify() reports unclassified tokens; here that is a CONFIG finding, not coverage."""

        def add(self, code, reason):
            findings.fail(EXIT_CONFIG, "CONFIG", reason)

    classify(current_rows, tokens_doc, _Sink())

    # Superseded revisions, for naming the one an answer was computed from. The lock's per-row
    # record is always one of them; --previous-plan adds copies of the plan kept as evidence
    # (`git show <old-sha>:RULES.md`). A hash match against any of these is not a wrong hash, it
    # is a right hash for a revision that is no longer current, and the failure says so.
    superseded = []
    for rid, row in sorted(rows.items()):
        if isinstance(row, dict) and (row.get("text_sha") or ""):
            superseded.append((f"{LOCK} (last agreement)", rid, row["text_sha"].strip()))
    for path in args.previous_plan:
        prev = Path(path)
        if not prev.is_absolute():
            prev = root / prev
        if not prev.is_file():
            print(f"FAIL CONFIG --previous-plan {path} does not exist")
            return EXIT_CONFIG
        try:
            prev_rows, prev_errors = parse_plan(prev.read_text(encoding="utf-8"), str(prev))
        except (OSError, UnicodeDecodeError) as exc:
            print(f"FAIL CONFIG --previous-plan {path} could not be read: {exc}")
            return EXIT_CONFIG
        if prev_errors:
            for err in prev_errors:
                print(f"FAIL CONFIG {err}")
            return EXIT_CONFIG
        for rid, row in prev_rows.items():
            superseded.append((str(prev), rid, digest(row["text"])))


    if plan_sha != epoch:
        findings.fail(EXIT_RULES_STALE, "RULES_STALE",
                      f"{LOCK} pins epoch {epoch}, and the plan at {plan_source} now hashes to "
                      f"{plan_sha}: the lock is behind the plan, so no answer can be judged "
                      f"current until it is re-agreed")

    if args.now:
        try:
            now = datetime.strptime(args.now, TIMEFMT).replace(tzinfo=timezone.utc)
        except ValueError:
            print(f"FAIL CONFIG --now {args.now!r} is not YYYY-MM-DDTHH:MM:SSZ")
            return EXIT_CONFIG
    else:
        now = datetime.now(timezone.utc)
    window = timedelta(minutes=args.probe_window_minutes)

    base = root / CLAIMS
    units = sorted(p for p in base.iterdir() if p.is_dir()) if base.is_dir() else []
    if not units:
        findings.note(f"no claim records under {CLAIMS}; nothing to answer for epoch {epoch[:12]}")
        for code, line in findings.lines:
            print(line)
        return EXIT_OK

    nonces = {}
    claims_seen = 0
    for unit_dir in units:
        unit = unit_dir.name
        files, bad_names = {}, []
        for f in sorted(unit_dir.iterdir()):
            if not f.is_file():
                continue
            m = RECORD.match(f.name)
            if not m:
                bad_names.append(f.name)
                continue
            files.setdefault(int(m.group(1)), {})[m.group(2)] = f
        if bad_names:
            findings.fail(EXIT_CONFIG, "CONFIG",
                          f"{CLAIMS}/{unit} holds files that are not NN.<role>.yml: "
                          f"{', '.join(sorted(bad_names))}")
            continue
        if not files:
            findings.fail(EXIT_CONFIG, "CONFIG", f"{CLAIMS}/{unit} holds no records")
            continue
        seqs = sorted(files)
        if seqs != list(range(1, seqs[-1] + 1)):
            findings.fail(EXIT_CONFIG, "CONFIG",
                          f"{CLAIMS}/{unit} cycles are not contiguous from 01: {seqs}")
            continue

        last_claim_path = files[seqs[-1]].get("claim")
        if last_claim_path is not None and archived_epochs:
            try:
                last_claim = parse_yaml(last_claim_path.read_text(encoding="utf-8"),
                                        f"{CLAIMS}/{unit}/{seqs[-1]:02d}.claim.yml")
            except YamlError:
                last_claim = None
            cited = ((last_claim or {}).get("rules_epoch") or "").strip()
            if cited in archived_epochs:
                findings.note(f"ARCHIVED {CLAIMS}/{unit}: its latest claim "
                              f"{CLAIMS}/{unit}/{seqs[-1]:02d}.claim.yml cites epoch "
                              f"{cited[:12]}, which this lock has passed through; it was judged "
                              f"when it was made")
                continue

        previous_claim_at = None
        for seq in seqs:
            tag = f"{CLAIMS}/{unit}/{seq:02d}"
            rec = {}
            for role, path in files[seq].items():
                try:
                    rec[role] = parse_yaml(path.read_text(encoding="utf-8"),
                                           f"{tag}.{role}.yml")
                except YamlError as exc:
                    findings.fail(EXIT_CONFIG, "CONFIG", str(exc))
                    rec[role] = None
            stamps = {}
            ok = True
            for role, field in (("announce", "announced_at"), ("probe", "issued_at"),
                                ("answer", "answered_at"), ("claim", "claimed_at")):
                if rec.get(role):
                    stamps[role] = parse_time(rec[role].get(field), f"{tag}.{role}.yml", findings)
                    ok = ok and stamps[role] is not None
            if not ok:
                continue

            ann, probe = rec.get("announce"), rec.get("probe")
            answer, claim = rec.get("answer"), rec.get("claim")

            if ann is None:
                if claim is not None:
                    findings.fail(EXIT_RULES_STALE, "RULES_STALE",
                                  f"{tag} has a claim but no announce: the epoch the party "
                                  f"believed current before starting is unrecorded")
            elif (ann.get("rules_sha") or "").strip() != epoch:
                findings.fail(EXIT_RULES_STALE, "RULES_STALE",
                              f"{tag}.announce publishes rules_sha "
                              f"{(ann.get('rules_sha') or 'missing')!r}; the lock is at {epoch}")

            if claim is None:
                if ann is not None and probe is None and now - stamps["announce"] > window:
                    findings.fail(EXIT_PROBE_UNANSWERED, "PROBE_UNANSWERED",
                                  f"{tag} announced at {ann.get('announced_at')} and no probe "
                                  f"was issued within {args.probe_window_minutes} minutes")
                elif probe is not None and answer is None and now - stamps["probe"] > window:
                    findings.fail(EXIT_PROBE_UNANSWERED, "PROBE_UNANSWERED",
                                  f"{tag} was probed at {probe.get('issued_at')} and no answer "
                                  f"arrived within {args.probe_window_minutes} minutes")
                continue

            claims_seen += 1

            if (claim.get("rules_epoch") or "").strip() != epoch:
                findings.fail(EXIT_RULES_STALE, "RULES_STALE",
                              f"{tag}.claim cites rules_epoch "
                              f"{(claim.get('rules_epoch') or 'missing')!r}; the lock is at "
                              f"{epoch}")

            if probe is None:
                findings.fail(EXIT_PROBE_UNANSWERED, "PROBE_UNANSWERED",
                              f"{tag} has a claim and no probe: nothing was ever asked")
                continue
            if ann is not None and stamps["probe"] < stamps["announce"]:
                findings.fail(EXIT_PROBE_UNANSWERED, "PROBE_UNANSWERED",
                              f"{tag}.probe was issued at {probe.get('issued_at')}, before the "
                              f"announce at {ann.get('announced_at')}: the challenge could have "
                              f"been prepared in advance")
            if previous_claim_at is not None and stamps["probe"] < previous_claim_at:
                findings.fail(EXIT_PROBE_UNANSWERED, "PROBE_UNANSWERED",
                              f"{tag}.probe was issued at {probe.get('issued_at')}, before the "
                              f"previous claim in this unit: this answer could be the previous "
                              f"one")
            nonce = (probe.get("nonce") or "").strip()
            if not nonce:
                findings.fail(EXIT_PROBE_UNANSWERED, "PROBE_UNANSWERED",
                              f"{tag}.probe carries no nonce")
            elif nonce in nonces:
                findings.fail(EXIT_PROBE_STALE, "PROBE_STALE",
                              f"{tag}.probe reuses nonce {nonce!r}, already used at "
                              f"{nonces[nonce]}")
            else:
                nonces[nonce] = tag

            if answer is None:
                findings.fail(EXIT_PROBE_UNANSWERED, "PROBE_UNANSWERED",
                              f"{tag} has a claim and no answer to the probe issued at "
                              f"{probe.get('issued_at')}")
                continue
            if stamps["answer"] < stamps["probe"]:
                findings.fail(EXIT_PROBE_UNANSWERED, "PROBE_UNANSWERED",
                              f"{tag}.answer was written at {answer.get('answered_at')}, before "
                              f"the probe at {probe.get('issued_at')}")
            if stamps["claim"] < stamps["answer"]:
                findings.fail(EXIT_PROBE_UNANSWERED, "PROBE_UNANSWERED",
                              f"{tag}.claim was made at {claim.get('claimed_at')}, before the "
                              f"answer at {answer.get('answered_at')}")

            rule = (probe.get("rule") or "").strip()
            if (claim.get("probe_nonce") or "").strip() != nonce:
                findings.fail(EXIT_PROBE_STALE, "PROBE_STALE",
                              f"{tag}.claim cites probe nonce "
                              f"{(claim.get('probe_nonce') or 'missing')!r}, the challenge was "
                              f"{nonce!r}")
            if (answer.get("nonce") or "").strip() != nonce:
                findings.fail(EXIT_PROBE_STALE, "PROBE_STALE",
                              f"{tag}.answer is for nonce "
                              f"{(answer.get('nonce') or 'missing')!r}, the challenge was "
                              f"{nonce!r}")
            if (answer.get("rules_sha") or "").strip() != epoch:
                findings.fail(EXIT_PROBE_STALE, "PROBE_STALE",
                              f"{tag}.answer is from epoch "
                              f"{(answer.get('rules_sha') or 'missing')!r}, the lock is at "
                              f"{epoch}")
            if (answer.get("rule") or "").strip() != rule:
                findings.fail(EXIT_PROBE_STALE, "PROBE_STALE",
                              f"{tag}.answer is about rule "
                              f"{(answer.get('rule') or 'missing')!r}, the challenge was "
                              f"{rule!r}")

            row = rows.get(rule)
            current = current_rows.get(rule)
            if not isinstance(row, dict) and current is None:
                findings.fail(EXIT_PROBE_STALE, "PROBE_STALE",
                              f"{tag}.probe names rule {rule!r}, which neither the plan nor "
                              f"{LOCK} contains")
            elif current is None:
                findings.fail(EXIT_PROBE_SUPERSEDED, "PROBE_SUPERSEDED",
                              f"{tag}.probe names rule {rule!r}, which {LOCK} records and the "
                              f"plan at {plan_source} no longer contains: the challenge is "
                              f"about a superseded revision")
            else:
                # Both values below are recomputed from the current plan and the current
                # registry. The lock's copies are only used to recognise an answer that is
                # consistent with the superseded revision, so the failure can name it.
                want_sha = digest(current["text"])
                given_sha = (answer.get("rule_sha") or "").strip()
                if given_sha != want_sha:
                    where = superseded_match(superseded, rule, given_sha) if given_sha else None
                    if where:
                        findings.fail(EXIT_PROBE_SUPERSEDED, "PROBE_SUPERSEDED",
                                      f"{tag}.answer gives rule_sha {given_sha} for {rule}, which "
                                      f"is that rule's text hash in a superseded revision "
                                      f"({where}); the plan at {plan_source} now hashes it to "
                                      f"{want_sha}. The answer is internally consistent with the "
                                      f"superseded revision and would pass a check that compared "
                                      f"it to the recorded hash")
                    else:
                        findings.fail(EXIT_PROBE_STALE, "PROBE_STALE",
                                      f"{tag}.answer gives rule_sha "
                                      f"{given_sha or 'missing'!r} for {rule}; the plan's "
                                      f"current text hashes to {want_sha}")
                served = current.get("checks") or []
                locked_served = []
                if isinstance(row, dict):
                    locked_served = row.get("checks") or []
                    if isinstance(locked_served, str):
                        locked_served = [locked_served]
                locked_served = [c for c in locked_served if c]
                cited = (answer.get("check") or "").strip()
                if not served:
                    findings.fail(EXIT_PROBE_UNANSWERED, "PROBE_UNANSWERED",
                                  f"{tag}.probe names {rule}, which no check in this repository "
                                  f"enforces yet, so the challenge cannot be answered")
                elif not cited:
                    findings.fail(EXIT_PROBE_STALE, "PROBE_STALE",
                                  f"{tag}.answer names no check for {rule}")
                elif cited not in served:
                    if cited in locked_served:
                        findings.fail(EXIT_PROBE_SUPERSEDED, "PROBE_SUPERSEDED",
                                      f"{tag}.answer names check {cited!r} for {rule}, which is "
                                      f"the check {LOCK} recorded at the last agreement; the "
                                      f"mapping in {REGISTRY} now gives {rule} "
                                      f"{', '.join(served)}: the answer was computed from a "
                                      f"superseded mapping")
                    else:
                        findings.fail(EXIT_PROBE_STALE, "PROBE_STALE",
                                      f"{tag}.answer names check {cited!r} for {rule}; the "
                                      f"mapping in {REGISTRY} gives {rule} "
                                      f"{', '.join(served)}")

            party = (claim.get("party") or "").strip()
            if ann is not None and (ann.get("party") or "").strip() != party:
                findings.fail(EXIT_PROBE_UNANSWERED, "PROBE_UNANSWERED",
                              f"{tag}.claim is made by {party!r}, the announce by "
                              f"{ann.get('party')!r}")
            if (answer.get("party") or "").strip() != party:
                findings.fail(EXIT_PROBE_UNANSWERED, "PROBE_UNANSWERED",
                              f"{tag}.claim is made by {party!r}, the answer by "
                              f"{(answer.get('party') or 'missing')!r}")

            previous_claim_at = stamps["claim"]

    for code, line in findings.lines:
        print(line)
    if not findings.codes():
        print(f"NOTE {claims_seen} claim(s) in {len(units)} unit(s) hold against epoch "
              f"{epoch[:12]}")
    return findings.exit_code()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
