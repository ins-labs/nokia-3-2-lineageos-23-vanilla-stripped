#!/usr/bin/env python3
"""CHK-VERDICT: the pass left one whole verdict document, and it agrees with the pass that wrote it.

Two plan rows, both decided from the document the pass now writes:

  B13 "verdict.json atomic every cycle, full schema; missing/stale/unparseable/absent field = FAIL
       | check: `verdict-schema`"
  C17 "Missing/stale/unparseable verdict = FAIL halt; silence never health | check: `verdict-stale`"

The plan names a verdict document and never a writer. `scripts/run-pass.sh` now writes one at the
end of every pass, including a failed one: `verdict.json` in the lane directory, built in a
temporary file in the same directory and renamed into place, so a reader never opens a
half-written document. Its fields are the contract this check decides:

    schema        "verdict/1"
    run_id        the run the pass belongs to
    variant       control | candidate
    verdict       PASS | FAIL | INFRA_FAIL | STALLED_PIPE | LOG_BRANCH_STALLED
    rc            the pass's own exit code
    reason        why it stopped, from exit-code.txt
    decided_at    UTC, second precision, when the verdict was written
    phases        boot_s, settle_s, pass_s - null where a boundary was never recorded
    settle_tier   the declared tier, or null
    guest_clock   the clock the phases were measured on, or null

What it decides, and how each decision reads the two rows:

  - **present**: no verdict.json is `VERDICT-MISSING`, and the check cannot run at all (exit 2).
    C17's "silence never health" is exactly this: a lane with no verdict has said nothing, and
    nothing is not a pass.
  - **whole**: a document that does not parse is `VERDICT-UNPARSEABLE`, which is also the shape a
    torn write takes. The writer renames a complete temporary file into place, so what a reader
    opens is either absent or whole; a document that parses as nothing is the consequence of a
    writer that did not.
  - **not left half-written**: a `verdict.json.tmp` still in the lane directory is
    `VERDICT-NOT-ATOMIC`: the rename never happened, so the document in place is from an earlier
    write, or from none.
  - **full schema**: every field above is present and of the right type, the verdict is one of the
    closed set, `rc` is an integer, `decided_at` is second-precision UTC, and `phases` carries the
    three keys (`VERDICT-SCHEMA`, `VERDICT-UNKNOWN-VALUE`).
  - **fresh**: `decided_at` is not earlier than the last phase boundary the pass recorded in
    `phase-clocks.tsv` (`VERDICT-STALE`). A verdict written before the pass ended is a verdict
    about a different pass. Absent `phase-clocks.tsv` is not evidence of staleness and is noted,
    not refused.
  - **consistent**: `verdict` and `rc` agree - PASS is rc 0 and nothing else is (`VERDICT-CONTRADICTS-EXIT`).
    A document that says PASS beside a non-zero exit is the contradiction C17 calls silence.

Codes:

  VERDICT-MISSING          no verdict.json in the lane directory (exit 2)
  VERDICT-UNPARSEABLE      the document is not one JSON object
  VERDICT-NOT-ATOMIC       a verdict.json.tmp is still there, so no rename happened
  VERDICT-SCHEMA           a field is missing, or is not the type the schema names
  VERDICT-UNKNOWN-VALUE    the verdict is not one of the plan's five terminal values
  VERDICT-STALE            decided_at is earlier than the pass's last recorded boundary
  VERDICT-CONTRADICTS-EXIT the verdict and the exit code disagree

What this check cannot decide, stated rather than papered over:

  - **Atomicity itself.** Whether the writer used a rename is not visible afterwards; what is
    visible is its consequences - the document is whole, and no temporary file was left behind.
  - **"Every cycle".** This lane is one pass, not the plan's verifier cycles, so the document is
    written once per pass. A lane that later grows cycles has to write one per cycle, and the
    check would then need the cycle id in the schema.
  - Whether the verdict is right. It is the pass's own statement about itself; the checks that
    judge the evidence are the others in this directory.

Usage:
  checks/check_verdict.py <lane-dir> [--json]

Exit 0 when the document is present, whole, atomic, full, fresh and consistent; 1 with one
`FATAL CHK-VERDICT <CODE> ...` line per break; 2 when it cannot run (no lane directory, no verdict).
"""
import argparse
import json
import re
import sys
from pathlib import Path

ID = "CHK-VERDICT"

SCHEMA = "verdict/1"
VERDICTS = ("PASS", "FAIL", "INFRA_FAIL", "STALLED_PIPE", "LOG_BRANCH_STALLED")
SECOND_UTC = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
PHASE_KEYS = ("boot_s", "settle_s", "pass_s")
REQUIRED = ("schema", "run_id", "variant", "verdict", "rc", "reason", "decided_at", "phases",
            "settle_tier", "guest_clock")


class Findings:
    def __init__(self):
        self.items = []
        self.notes = []

    def add(self, code, detail):
        self.items.append((code, detail))

    def note(self, line):
        self.notes.append(line)


def check_schema(doc, findings):
    for key in REQUIRED:
        if key not in doc:
            findings.add("VERDICT-SCHEMA",
                         f"verdict.json has no `{key}`: B13's full schema names every field, and a "
                         f"reader who has to guess one is reading a different document")
    if doc.get("schema") != SCHEMA:
        findings.add("VERDICT-SCHEMA",
                     f"verdict.json schema is {doc.get('schema')!r}, and this check reads {SCHEMA!r}")
    verdict = doc.get("verdict")
    if verdict not in VERDICTS:
        findings.add("VERDICT-UNKNOWN-VALUE",
                     f"verdict.json says verdict={verdict!r}; the plan's terminal values are "
                     f"{', '.join(VERDICTS)}")
    rc = doc.get("rc")
    if not isinstance(rc, int) or isinstance(rc, bool):
        findings.add("VERDICT-SCHEMA", f"verdict.json `rc` is not an integer: {rc!r}")
    if not isinstance(doc.get("decided_at"), str) or not SECOND_UTC.match(doc.get("decided_at", "")):
        findings.add("VERDICT-SCHEMA",
                     f"verdict.json `decided_at` is {doc.get('decided_at')!r}: C17 orders verdicts "
                     f"by time, so the stamp is second-precision UTC ending in Z")
    phases = doc.get("phases")
    if not isinstance(phases, dict):
        findings.add("VERDICT-SCHEMA", f"verdict.json `phases` is not an object: {phases!r}")
    else:
        for key in PHASE_KEYS:
            if key not in phases:
                findings.add("VERDICT-SCHEMA",
                             f"verdict.json `phases` has no `{key}`: a phase that was never "
                             f"recorded is null, not absent")
            elif phases[key] is not None and not isinstance(phases[key], (int, float)):
                findings.add("VERDICT-SCHEMA",
                             f"verdict.json `phases.{key}` is neither a number nor null: "
                             f"{phases[key]!r}")
    for key in ("run_id", "variant", "reason"):
        if not isinstance(doc.get(key), str):
            findings.add("VERDICT-SCHEMA", f"verdict.json `{key}` is not a string: {doc.get(key)!r}")
    for key in ("settle_tier", "guest_clock"):
        if key in doc and doc[key] is not None and not isinstance(doc[key], str):
            findings.add("VERDICT-SCHEMA",
                         f"verdict.json `{key}` is neither a string nor null: {doc[key]!r}")


def check_consistency(doc, lane, findings):
    rc = doc.get("rc")
    verdict = doc.get("verdict")
    if isinstance(rc, int) and verdict in VERDICTS:
        if verdict == "PASS" and rc != 0:
            findings.add("VERDICT-CONTRADICTS-EXIT",
                         f"verdict.json says PASS and rc={rc}: a pass that did not exit 0 has not "
                         f"passed, and a document that says so is the silence C17 refuses")
        if verdict != "PASS" and rc == 0:
            findings.add("VERDICT-CONTRADICTS-EXIT",
                         f"verdict.json says {verdict} and rc=0: a clean exit beside a failing "
                         f"verdict is a document that cannot say what happened")

    clocks = lane / "phase-clocks.tsv"
    decided = doc.get("decided_at")
    if not clocks.is_file():
        findings.note(f"NOTE {ID} phase-clocks.tsv is absent, so freshness is not decided: an "
                      f"absent clock is not evidence that the verdict is stale")
        return
    if not isinstance(decided, str):
        return
    last = None
    for n, raw in enumerate(clocks.read_text(encoding="utf-8", errors="replace").split("\n"), 1):
        if n == 1:
            continue
        fields = raw.split("\t")
        if fields and fields[0].strip():
            last = fields[0].strip()
    if last and decided < last:
        findings.add("VERDICT-STALE",
                     f"verdict.json was decided at {decided} and phase-clocks.tsv records a "
                     f"boundary at {last}: the verdict was written before the pass ended, so it "
                     f"is a verdict about an earlier pass")


def main(argv):
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("lane_dir", nargs="?")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("-h", "--help", action="store_true")
    args, unknown = ap.parse_known_args(argv)
    if args.help:
        print(__doc__)
        return 0
    if unknown:
        print(f"FATAL {ID} VERDICT-ARGS unknown argument(s): {' '.join(unknown)}", file=sys.stderr)
        return 2
    if not args.lane_dir:
        print(f"FATAL {ID} VERDICT-ARGS no lane directory given", file=sys.stderr)
        return 2
    lane = Path(args.lane_dir).resolve()
    if not lane.is_dir():
        print(f"FATAL {ID} VERDICT-ARGS {lane} is not a directory", file=sys.stderr)
        return 2
    path = lane / "verdict.json"
    if not path.is_file():
        print(f"FATAL {ID} VERDICT-MISSING {path} is missing: C17's silence is not health, and a "
              f"lane with no verdict has said nothing", file=sys.stderr)
        return 2

    findings = Findings()
    try:
        doc = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except json.JSONDecodeError as exc:
        print(f"FATAL {ID} VERDICT-UNPARSEABLE {path} is not one JSON object: {exc}. A torn write "
              f"is the shape of a document that was never renamed into place", file=sys.stderr)
        return 1
    if not isinstance(doc, dict):
        print(f"FATAL {ID} VERDICT-UNPARSEABLE {path} holds a {type(doc).__name__}, not an object",
              file=sys.stderr)
        return 1
    if (lane / "verdict.json.tmp").exists():
        findings.add("VERDICT-NOT-ATOMIC",
                     "verdict.json.tmp is still in the lane directory: the write never renamed "
                     "into place, so the document in place is from an earlier write or from none")

    check_schema(doc, findings)
    check_consistency(doc, lane, findings)

    phases = doc.get("phases") if isinstance(doc.get("phases"), dict) else {}
    print(f"verdict:  {doc.get('verdict')} rc={doc.get('rc')} at {doc.get('decided_at')}")
    print(f"phases:   boot {phases.get('boot_s')}s, settle {phases.get('settle_s')}s, pass "
          f"{phases.get('pass_s')}s; tier {doc.get('settle_tier')}, clock {doc.get('guest_clock')}")
    findings.note(f"NOTE {ID} atomicity is decided by its consequences - the document is whole and "
                  f"no temporary file was left - not by watching the rename")
    for line in findings.notes:
        print(line)
    if args.json:
        print(json.dumps({"id": ID, "verdict": not findings.items, "document": doc,
                          "findings": [{"code": c, "detail": d} for c, d in findings.items],
                          "notes": findings.notes}, indent=2))
    if findings.items:
        sys.stdout.flush()
        for code, detail in findings.items:
            print(f"FATAL {ID} {code} {detail}", file=sys.stderr)
        named = ", ".join(sorted({c for c, _ in findings.items}))
        print(f"{ID}: the verdict document does not hold ({named})", file=sys.stderr)
        return 1
    if not args.json:
        print(f"PASS {ID} one whole verdict document, full schema, fresh, and consistent with the "
              f"pass that wrote it, at {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
