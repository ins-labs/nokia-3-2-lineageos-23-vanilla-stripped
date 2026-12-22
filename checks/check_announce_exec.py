#!/usr/bin/env python3
"""CHK-ANNOUNCE-EXEC: every executed action was announced, and the announcement names the command.

Plan row C6 (`moos-labs/gsi-boot-review`, RULES.md at 45a62d4):

  "Every action announced before execution, second-precision UTC+mono, exact command, expected
   effect | check: `announce-before-exec`"

The plan names a check and no artefact. Two records exist in this repository already, and
CHK-BYPASS-SCAN reads them for a different question, so this check reads the same two and says so:

  --announce FILE   one JSON object per line: the lane's announcements
  --snapshot FILE   the lane's process-group snapshot (the format CHK-BYPASS-SCAN defines)

CHK-BYPASS-SCAN asks *whether a process carries an announced id at all*. Its own docstring says
what it leaves: "It does not check that the announced id was ever announced before the process
started, and it does not check that the command matches the announcement's `exact_command`. That
is the announce/ack correlation in `announce-before-exec`." This check is that missing half, and
it does not repeat the scan: it takes the ids the scan would find announced and decides the three
things the announcement itself claims.

What it decides:

  - the record's contract: `action_id`, `actor`, `announce_utc` at second precision ending in `Z`,
    `announce_mono`, `exact_command`, and `expected_effect` naming a source, a pattern and a
    positive window in seconds. A record missing any of them does not say what was announced, for
    what effect, or when.
  - announce before execution: for every action id that appears in the snapshot - that is, for
    every action the lane actually ran - the record must carry `exec_utc`/`exec_mono`, and the
    execution must not precede the announcement on either clock. A record with no execution time
    cannot show that the announcement came first, so it is refused rather than assumed.
  - the exact command: some process carrying that action id must have a `cmdline` equal, byte for
    byte, to the announced `exact_command`. The wrapper that sets the id carries the wrapper's own
    command line, so the check looks for the announced command among the processes carrying the
    id rather than requiring every one of them to match.

Codes:

  ANN-RECORD-UNPARSEABLE   a line of the announce file is not a JSON object
  ANN-SCHEMA               a record is missing a field C6 names, or a field has the wrong shape
  ANN-TIME-PRECISION       announce_utc or exec_utc is not second-precision UTC ending in Z
  ANN-ID-DUPLICATE         two records claim one action id
  ANN-EXEC-NOT-RECORDED    an action the snapshot shows running has no execution time recorded
  ANN-ORDER                the execution precedes the announcement on UTC or on the mono clock
  ANN-CMD-MISMATCH         no process carrying the id ran the announced `exact_command`

What this check cannot decide, stated rather than papered over:

  - Whether the announcement happened before the process was *created*. The execution times are
    written by the same wrapper that writes the announcement; a wrapper that stamps both at exit
    would satisfy this check. What it refuses is an announcement with no execution record and an
    execution earlier than its announcement, which is the state C6 names.
  - Whether the announced `expected_effect` was observed. That is the ack and verdict side
    (`ack_latency_s`, `verdict-schema`), not this record.
  - Whether the id was announced to the other party, or read by it. The record is one side's.

Usage:
  checks/check_announce_exec.py --announce FILE --snapshot FILE [--json]

Exit 0 when every record holds and every executed action was announced before it ran with the
command it announced, 1 with one `FATAL CHK-ANNOUNCE-EXEC <CODE> ...` line per break, 2 when the
check cannot run (a file is missing, a flag is wrong).
"""
import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

ID = "CHK-ANNOUNCE-EXEC"

SECOND_UTC = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
REQUIRED = ("action_id", "actor", "announce_utc", "announce_mono", "exact_command",
            "expected_effect")


class Findings:
    def __init__(self):
        self.items = []
        self.notes = []

    def add(self, code, detail):
        self.items.append((code, detail))

    def note(self, line):
        self.notes.append(line)


def number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def parse_utc(text):
    try:
        return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ")
    except (TypeError, ValueError):
        return None


def load_announce(path, findings):
    records = []
    for n, raw in enumerate(path.read_text(encoding="utf-8").split("\n"), 1):
        line = raw.strip()
        if not line:
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            findings.add("ANN-RECORD-UNPARSEABLE", f"{path.name}:{n} is not JSON: {exc}")
            continue
        if not isinstance(record, dict):
            findings.add("ANN-RECORD-UNPARSEABLE",
                         f"{path.name}:{n} is {type(record).__name__}, not a JSON object")
            continue
        records.append((n, record))
    return records


def check_schema(n, record, findings):
    for key in REQUIRED:
        if key not in record:
            findings.add("ANN-SCHEMA",
                         f"announce:{n} has no `{key}`: C6's announcement names the action, the "
                         f"clock, the exact command and the expected effect, and a record missing "
                         f"one of them does not say what was announced")
            return False
    ok = True
    for key in ("action_id", "actor", "exact_command"):
        if not isinstance(record[key], str) or not record[key].strip():
            findings.add("ANN-SCHEMA",
                         f"announce:{n} `{key}` is not a non-empty string: {record[key]!r}")
            ok = False
    if not number(record["announce_mono"]) or record["announce_mono"] < 0:
        findings.add("ANN-SCHEMA",
                     f"announce:{n} `announce_mono` is not a non-negative number: "
                     f"{record['announce_mono']!r}")
        ok = False
    effect = record["expected_effect"]
    if not isinstance(effect, dict):
        findings.add("ANN-SCHEMA",
                     f"announce:{n} `expected_effect` is not an object: {effect!r}")
        ok = False
    else:
        for key in ("source", "pattern"):
            if not isinstance(effect.get(key), str) or not effect.get(key, "").strip():
                findings.add("ANN-SCHEMA",
                             f"announce:{n} `expected_effect.{key}` is not a non-empty string: "
                             f"{effect.get(key)!r}")
                ok = False
        if not number(effect.get("window_s")) or effect.get("window_s", 0) <= 0:
            findings.add("ANN-SCHEMA",
                         f"announce:{n} `expected_effect.window_s` is not a positive number of "
                         f"seconds: {effect.get('window_s')!r}")
            ok = False
    for key in ("announce_utc", "exec_utc"):
        if key in record and isinstance(record[key], str) and not SECOND_UTC.match(record[key]):
            findings.add("ANN-TIME-PRECISION",
                         f"announce:{n} `{key}` is {record[key]!r}: C6 asks for second-precision "
                         f"UTC ending in Z, and a value that is not that cannot be ordered against "
                         f"another party's record")
            ok = False
    if "exec_mono" in record and (not number(record["exec_mono"]) or record["exec_mono"] < 0):
        findings.add("ANN-SCHEMA",
                     f"announce:{n} `exec_mono` is not a non-negative number: "
                     f"{record['exec_mono']!r}")
        ok = False
    return ok


def snapshot_ids(snapshot, findings):
    """action id -> the cmdlines of the processes carrying it."""
    ids = {}
    procs = snapshot.get("procs")
    if not isinstance(procs, list) or not procs:
        findings.add("ANN-ARGS",
                     "the snapshot carries no `procs` list: without the processes that ran there "
                     "is nothing to compare an announcement with")
        return None
    for proc in procs:
        for action_id in proc.get("action_ids") or []:
            ids.setdefault(action_id, []).append(proc.get("cmdline") or "")
    return ids


def main(argv):
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("--announce")
    ap.add_argument("--snapshot")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("-h", "--help", action="store_true")
    args, unknown = ap.parse_known_args(argv)
    if args.help:
        print(__doc__)
        return 0
    if unknown:
        print(f"FATAL {ID} ANN-ARGS unknown argument(s): {' '.join(unknown)}", file=sys.stderr)
        return 2
    if not args.announce or not args.snapshot:
        print(f"FATAL {ID} ANN-ARGS --announce and --snapshot are both required: C6 decides an "
              f"announcement against the execution it precedes", file=sys.stderr)
        return 2

    announce_path, snapshot_path = Path(args.announce), Path(args.snapshot)
    for path in (announce_path, snapshot_path):
        if not path.is_file():
            print(f"FATAL {ID} ANN-ARGS {path} is not a file", file=sys.stderr)
            return 2
    try:
        snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        print(f"FATAL {ID} ANN-ARGS {snapshot_path} is not JSON: {exc}", file=sys.stderr)
        return 2

    findings = Findings()
    records = load_announce(announce_path, findings)
    if not records:
        print(f"FATAL {ID} ANN-ARGS {announce_path} holds no announcement: an empty announce file "
              f"is not a lane that announced nothing, it is a file with nothing in it",
              file=sys.stderr)
        return 2

    by_id = {}
    for n, record in records:
        if not check_schema(n, record, findings):
            continue
        action_id = record["action_id"]
        if action_id in by_id:
            findings.add("ANN-ID-DUPLICATE",
                         f"announce:{n} announces {action_id} again (first at announce:"
                         f"{by_id[action_id][0]}): two announcements for one id cannot say which "
                         f"one the execution answered")
            continue
        by_id[action_id] = (n, record)

    executed = snapshot_ids(snapshot, findings)
    if executed is None:
        for code, detail in findings.items:
            print(f"FATAL {ID} {code} {detail}", file=sys.stderr)
        return 2

    checked = 0
    for action_id, cmdlines in sorted(executed.items()):
        if action_id not in by_id:
            # Whether an id was announced at all is CHK-BYPASS-SCAN's question, not this one.
            findings.note(f"NOTE {ID} {action_id} ran without an announcement record; that is "
                          f"CHK-BYPASS-SCAN's finding, and this check does not repeat it")
            continue
        n, record = by_id[action_id]
        checked += 1
        if "exec_utc" not in record or "exec_mono" not in record:
            findings.add("ANN-EXEC-NOT-RECORDED",
                         f"announce:{n} {action_id} ran (the snapshot carries it) and the record "
                         f"holds no exec_utc/exec_mono: C6 is announce *before* execution, and a "
                         f"record with no execution time cannot show the order")
        else:
            announced_utc = parse_utc(record["announce_utc"])
            executed_utc = parse_utc(record["exec_utc"])
            if announced_utc and executed_utc and executed_utc < announced_utc:
                findings.add("ANN-ORDER",
                             f"announce:{n} {action_id} was executed at {record['exec_utc']} and "
                             f"announced at {record['announce_utc']}: the execution precedes the "
                             f"announcement on the UTC clock")
            if record["exec_mono"] < record["announce_mono"]:
                findings.add("ANN-ORDER",
                             f"announce:{n} {action_id} exec_mono {record['exec_mono']} is before "
                             f"announce_mono {record['announce_mono']}: the execution precedes the "
                             f"announcement on the mono clock")
        if record["exact_command"] not in cmdlines:
            findings.add("ANN-CMD-MISMATCH",
                         f"announce:{n} {action_id} announced `{record['exact_command'][:120]}`, "
                         f"and the processes carrying that id ran "
                         f"{'; '.join(c[:80] for c in cmdlines) or 'nothing'}: C6's announcement "
                         f"names the exact command, so a different command is a different action")

    print(f"announce: {announce_path}: {len(records)} records, {len(by_id)} ids")
    print(f"snapshot: {snapshot_path}: {sum(len(v) for v in executed.values())} processes carrying "
          f"{len(executed)} action id(s)")
    print(f"decided:  {checked} executed action(s) announced before they ran with the announced "
          f"command")
    findings.note(f"NOTE {ID} the execution times are the wrapper's own record: this check refuses "
                  f"an announcement with no execution time and an execution before its "
                  f"announcement, and cannot prove the wrapper stamped them honestly")
    for line in findings.notes:
        print(line)
    if args.json:
        print(json.dumps({"id": ID, "announce_before_exec": not findings.items,
                          "findings": [{"code": c, "detail": d} for c, d in findings.items],
                          "notes": findings.notes}, indent=2))
    if findings.items:
        sys.stdout.flush()
        for code, detail in findings.items:
            print(f"FATAL {ID} {code} {detail}", file=sys.stderr)
        named = ", ".join(sorted({c for c, _ in findings.items}))
        print(f"{ID}: not every action was announced before it ran ({named})", file=sys.stderr)
        return 1
    if not args.json:
        print(f"PASS {ID} every executed action was announced before it ran, with the command it "
              f"announced, at {announce_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
