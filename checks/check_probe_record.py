#!/usr/bin/env python3
"""CHK-PROBE-RECORD: one probe per epoch, and no challenge on the halt path.

Plan row D14 (`moos-labs/gsi-boot-review`, RULES.md at fc1d9764):

  "Random probe ≤1/epoch off halt path; 2 misses = halt"

CHK-CONTEXT-EPOCH already decides the *answer* side of a probe: it must be for the nonce, from the
current epoch, and carry the current rule hash and check id. What no check decided is the *record*:
that a probe is a scarce, one-per-epoch event rather than something a party can issue at will, and
that a probe is never issued where the lane is already halting - a challenge on the halt path is a
challenge nobody can answer honestly, and a miss there would count against a party that was never
given a fair chance to answer.

It reads the same records CHK-CONTEXT-EPOCH reads, in the same place:

    checks/claims/<unit>/NN.announce.yml    the epoch the unit announced
    checks/claims/<unit>/NN.probe.yml       the probe: rule, nonce, issued_at
    checks/claims/<unit>/NN.claim.yml       (read only to know a unit finished)

and the lock, for the epoch in force and the epochs it has passed through.

What it decides:

  - **PROBE-PER-EPOCH**: more than one probe against the same announced epoch. One is the row's
    whole allowance. Refused by name with the epoch and the probe files.
  - **PROBE-NONCE-REUSED**: the same nonce in two probes, in any epochs. A nonce that appears twice
    is a challenge that can be replayed, which makes the answer to it worthless.
  - **PROBE-ON-HALT-PATH**: a probe issued after a halt marker for its unit exists
    (`checks/claims/<unit>/halt`). No unit carries one today, so this is the rule being ready
    rather than the rule being exercised - said plainly, because a check that has never refused
    anything is not evidence.
  - **PROBE-RECORD-UNREADABLE**: a probe file that cannot be parsed, exit 2.

What it does not prove: that the probe was chosen at random, that the verifier is a different party
(CHK-C11-PARTY), or that a miss was counted. It proves the record is shaped like one probe per
epoch with unique nonces, which is what the row's "≤1/epoch" can be decided on from files.

Exit: 0 the record holds or there is nothing to judge, 1 the record is refused, 2 unreadable.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from coverage import LOCK, YamlError, parse_yaml  # noqa: E402  (one YAML subset, one lock)

ID = "CHK-PROBE-RECORD"
CLAIMS = "checks/claims"
EXIT_REFUSED = 1
EXIT_UNREADABLE = 2


def main(argv):
    root = Path(argv[0]) if argv and not argv[0].startswith("-") else Path.cwd()
    if argv and argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    claims = root / CLAIMS
    findings = []

    probes = []          # (unit, seq, path, rule, nonce)
    announced = {}       # (unit, seq) -> epoch
    if claims.is_dir():
        for unit_dir in sorted(p for p in claims.iterdir() if p.is_dir()):
            for f in sorted(unit_dir.glob("*.probe.yml")):
                seq = f.name.split(".")[0]
                try:
                    rec = parse_yaml(f.read_text(encoding="utf-8"), str(f))
                except (YamlError, OSError) as exc:
                    print(f"FATAL {ID} PROBE-RECORD-UNREADABLE {exc}", file=sys.stderr)
                    return EXIT_UNREADABLE
                probes.append((unit_dir.name, seq, str(f), (rec.get("rule") or "").strip(),
                               (rec.get("nonce") or "").strip()))
            for f in sorted(unit_dir.glob("*.announce.yml")):
                seq = f.name.split(".")[0]
                try:
                    rec = parse_yaml(f.read_text(encoding="utf-8"), str(f))
                except (YamlError, OSError) as exc:
                    print(f"FATAL {ID} PROBE-RECORD-UNREADABLE {exc}", file=sys.stderr)
                    return EXIT_UNREADABLE
                announced[(unit_dir.name, seq)] = (rec.get("rules_sha") or "").strip()

    # one probe per announced epoch
    per_epoch = {}
    for unit, seq, path, rule, nonce in probes:
        epoch = announced.get((unit, seq), "")
        per_epoch.setdefault(epoch, []).append((unit, seq, path))
    for epoch, used in sorted(per_epoch.items()):
        if len(used) > 1:
            named = ", ".join(f"{u}/{s}" for u, s, _ in used)
            findings.append(f"FAIL {ID} PROBE-PER-EPOCH {len(used)} probes were issued against "
                            f"epoch {(epoch or 'unannounced')[:12]}: {named}. D14 allows one per "
                            f"epoch, so the second challenge was issued outside the rule")

    # a nonce that appears twice is a replayable challenge
    by_nonce = {}
    for unit, seq, path, rule, nonce in probes:
        if nonce:
            by_nonce.setdefault(nonce, []).append(f"{unit}/{seq}")
    for nonce, where in sorted(by_nonce.items()):
        if len(where) > 1:
            findings.append(f"FAIL {ID} PROBE-NONCE-REUSED nonce {nonce} was issued in "
                            f"{', '.join(where)}: an answer to it proves nothing about the second")

    # a probe after a halt marker is a challenge nobody can answer fairly
    for unit, seq, path, rule, nonce in probes:
        halt = claims / unit / "halt"
        if halt.exists():
            findings.append(f"FAIL {ID} PROBE-ON-HALT-PATH {unit}/{seq} was issued while "
                            f"{CLAIMS}/{unit}/halt exists: a challenge on the halt path is not a "
                            f"fair challenge and a miss there counts against the wrong party")

    for line in findings:
        print(line)
    if findings:
        return EXIT_REFUSED
    if not probes:
        print(f"PASS: {ID} no probe has been issued, so there is nothing to judge")
    else:
        print(f"PASS: {ID} {len(probes)} probe(s) across {len(per_epoch)} epoch(s), one per epoch, "
              f"nonces unique, none on a halt path")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
