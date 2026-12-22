#!/usr/bin/env python3
"""CHK-LEDGER-ADMIT: a proposed ledger entry is admitted or refused, mechanically.

Plan row A7: "One named variable per lane; clone configs rejected mechanically"
(`moos-labs/gsi-boot-review`, RULES.md at 45a62d4). The plan's own code for this rule is the
`admit()` sketch in 08-consolidated-plan.md section 9.1:

    if any(r["config_sha"] == row["config_sha"] for r in inflight):
        raise Reject("clone config")
    diff = [k for k in row["config"] if row["config"][k] != row["parent"][k]]
    if row["variable"] != "control" and diff != [row["variable"]]:
        raise Reject(f"diff {diff} != [{row['variable']}]")

and section 7 adds the duplicate rule: "no third identical run (ledger rejects duplicate
config_sha)"; "ledger rejects a second in-flight row with the same config hash; variant must
differ from parent in exactly one key, named `variable`". The row's fields are section 8's:
`ts, lane, run_id, config_sha, variable, parent_sha, commit_sha, artifact_sha256[], verdict,
owner`, in an append-only JSONL ledger.

So this check decides five things about one proposed entry, from the entry plus the config
artefacts the lane records:

  1. every field the plan names is present and of the right shape        LEDGER-SCHEMA
  2. the entry's config is not already in the ledger                     LEDGER-DUP-INFLIGHT,
                                                                         LEDGER-DUP-EXISTING
  3. the entry and the lane's config artefact are the same config        LEDGER-CONFIG-CONFLICT
  4. a variant differs from its parent in exactly its named variable     LEDGER-DIFF-MULTI,
                                                                         LEDGER-DIFF-NONE,
                                                                         LEDGER-DIFF-OTHER,
                                                                         LEDGER-VARIABLE-UNKNOWN,
                                                                         LEDGER-PARENT-UNKNOWN
  5. the config map is the map DEF-3 describes and the recorded hashes
     are the hashes of the maps they name                                LEDGER-CONFIG-SHA,
                                                                         LEDGER-PARENT-SHA,
                                                                         LEDGER-CONFIG-EXCLUDED-KEY,
                                                                         LEDGER-CONFIG-RUN-IDENTITY,
                                                                         LEDGER-CONFIG-TYPE,
                                                                         LEDGER-KEYSET

Usage:
  checks/check_ledger_admit.py <lane-dir> [--ledger PATH] [--entry PATH] [--json]

  <lane-dir> is the lane's output directory. Defaults inside it:
    ledger-entry.json   the entry the lane proposes to append
    ledger.jsonl        the ledger as it stands (also tried: state/attempts.jsonl)
    config.json         the lane's config map, if the entry does not carry `config` inline
    parent.json         the parent entry's config map, if it is not resolvable from the ledger

Exit 0 admit, 1 refuse with one `FATAL CHK-LEDGER-ADMIT <CODE> ...` line per violation,
2 when the check cannot run (no lane directory, no ledger, an unparseable ledger).

What the plan does not say, and this check therefore does not decide:

  - How `config_sha` is derived, past DEF-3. RULES.md's "Definitions the checks read" section
    (DEF-3) defines it: sha256 over the config map in canonical JSON, sorted keys, separators
    (",", ":"), UTF-8, no trailing newline, types as part of the value, effective value not
    default. This check recomputes that hash from the map the row is admitted on and refuses a
    row whose recorded string is not that hash (LEDGER-CONFIG-SHA); binds a resolved parent's
    map to `parent_sha` the same way (LEDGER-PARENT-SHA); refuses a map carrying one of DEF-3's
    excluded names (LEDGER-CONFIG-EXCLUDED-KEY) or reproducing the row's own run identity under
    another key (LEDGER-CONFIG-RUN-IDENTITY), because either makes the hash a function of the
    run and the duplicate rule dead; refuses a float in the map (LEDGER-CONFIG-TYPE); and
    refuses a variant whose key set is not its parent's (LEDGER-KEYSET).
    What it still does not decide, and does not pretend to:
      * whether the map holds the effective value rather than a default - that needs the
        dispatch record, and these artefacts do not carry one, so a map that recorded a default
        hashes correctly and is admitted;
      * DEF-3's included side as a closed vocabulary. The definition lists what is included
        semantically (image digest, harness commit and stage, QEMU machine/cpu/smp/mem/accel/
        devices/hostfwd/VNC, guest rc lines and props, packages disabled, `settings put` keys,
        capture size, doom timings, the variable's value) and gives no literal key names, so a
        key that is neither excluded nor an identity value is admitted and printed in the NOTE
        with its name. Closing that needs the dispatch contract's own key names, not a guess.
      * whether the map is the config the lane actually dispatched, for the same reason: row
        A8's "vs dispatched inputs" has no input to compare against in these artefacts.
  - Which `verdict` values are terminal. The plan names PASS, FAIL, INFRA_FAIL, STALLED_PIPE
    and LOG_BRANCH_STALLED in its prose and never gives the closed set. This check treats
    those five as recorded and anything else as still in flight, which refuses more rather
    than less, and prints a NOTE naming the unrecognised value.
  - Whether a `variable: control` row may differ from its parent. The plan's own code exempts
    control from the diff rule (section 9.1), so this check admits it and prints the diff as a
    NOTE. Row A8's pin (arm64, 4 cores, `-m 8192`, ramfb 1280x800) is not decided here either:
    this check binds the hash to the map, it does not assert what the map must contain.
"""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

ID = "CHK-LEDGER-ADMIT"
ROOT = Path(__file__).resolve().parent.parent

# Section 8's row. `verdict` may be empty on a row proposed before the lane runs, and
# `artifact_sha256` may be empty before there are artifacts, so neither is required non-empty.
FIELDS = ("ts", "lane", "run_id", "config_sha", "variable", "parent_sha", "commit_sha",
          "artifact_sha256", "verdict", "owner")
# DEF-3's exclusion list, by name: the ledger's own columns and anything about the run rather
# than about the dispatch. A config map carrying one of these hashes per run.
DEF3_EXCLUDED = ("ts", "lane", "run_id", "owner", "variable", "parent_sha",
                 "artifact_sha256", "verdict", "commit_sha")
# The run identity a map value may not reproduce, whatever key it hides under.
DEF3_IDENTITY = ("run_id", "lane", "ts", "owner", "commit_sha")
SHA256 = re.compile(r"^[0-9a-f]{64}$")
# Named in the plan's prose; see the docstring. Everything else counts as in flight.
TERMINAL = ("PASS", "FAIL", "INFRA_FAIL", "STALLED_PIPE", "LOG_BRANCH_STALLED")
CONTROL = "control"


class Findings:
    def __init__(self):
        self.items = []
        self.notes = []

    def add(self, code, detail):
        self.items.append((code, detail))

    def note(self, line):
        self.notes.append(line)


def load_json(path, what, findings, missing_code):
    """Return the parsed object, or None with a finding already recorded."""
    if not path.is_file():
        findings.add(missing_code, f"{what} {path} does not exist")
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        findings.add(missing_code, f"{what} {path} is not readable JSON: {exc}")
        return None


def load_ledger(path, findings):
    """The ledger as a list of entries. A line that is not an object is fatal: a check that
    skips a line it cannot read is checking a ledger it did not see."""
    if not path.is_file():
        return None
    entries = []
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        findings.add("LEDGER-UNREADABLE", f"{path}: {exc}")
        return None
    for n, line in enumerate(text.split("\n"), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError as exc:
            findings.add("LEDGER-UNPARSEABLE", f"{path}:{n} is not JSON: {exc}")
            return None
        if not isinstance(row, dict):
            findings.add("LEDGER-UNPARSEABLE", f"{path}:{n} is a {type(row).__name__}, not an entry")
            return None
        entries.append((n, row))
    return entries


def find_ledger(lane_dir, explicit):
    if explicit:
        return Path(explicit)
    for rel in ("ledger.jsonl", "state/attempts.jsonl"):
        candidate = lane_dir / rel
        if candidate.is_file():
            return candidate
    return lane_dir / "ledger.jsonl"


def config_of(row):
    cfg = row.get("config")
    return cfg if isinstance(cfg, dict) else None


def canonical_config(config):
    """DEF-3's canonical form: sorted keys, separators (",", ":"), UTF-8, no trailing newline.

    Types are part of the value, because JSON keeps them: `8192` and `"8192"` are different maps
    and hash differently, which is the point of hashing the map rather than a rendering of it.
    """
    return json.dumps(config, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")


def config_sha_of(config):
    """The hash DEF-3 says `config_sha` is."""
    return hashlib.sha256(canonical_config(config)).hexdigest()


def floats_in(config, path=""):
    """Every float in the map, by dotted path. DEF-3: integers, booleans, no floats."""
    out = []
    if isinstance(config, dict):
        for k, v in config.items():
            out.extend(floats_in(v, f"{path}.{k}" if path else str(k)))
    elif isinstance(config, list):
        for i, v in enumerate(config):
            out.extend(floats_in(v, f"{path}[{i}]"))
    elif isinstance(config, float):
        out.append(path)
    return out


def config_definition(entry, child, parent, parent_sha, findings):
    """DEF-3, decided from the artefacts: what the map may hold, and that its hash is the one
    recorded.

    Without the binding the ledger's duplicate rule is a string comparison a lane defeats by
    varying the string: two identical configs recorded under two hashes are two rows and a
    clone lane is admitted. Recomputing the hash makes the recorded string a commitment to the
    map instead of a label for it. The key rules exist for the same reason: a map carrying
    `run_id` hashes uniquely per run, which kills duplicate detection as surely as a wrong hash
    does.
    """
    recorded = (entry.get("config_sha") or "").strip()
    if child is not None:
        if not child:
            findings.add("LEDGER-NO-CONFIG",
                         "the config map is empty; DEF-3 hashes what the dispatch fixes, and an "
                         "empty map commits to nothing while still producing a hash")
            return
        excluded = sorted(k for k in child if k in DEF3_EXCLUDED)
        if excluded:
            findings.add("LEDGER-CONFIG-EXCLUDED-KEY",
                         f"the config map carries {', '.join(excluded)}, which DEF-3 excludes: "
                         f"the map holds what the dispatch fixes, never a ledger column or "
                         f"anything about the run. A hash over run identity makes every run "
                         f"unique and the duplicate rule dead")
        identity = []
        for field in DEF3_IDENTITY:
            value = entry.get(field)
            if not isinstance(value, str) or not value.strip():
                continue
            for k, v in sorted(child.items()):
                if k in DEF3_EXCLUDED:
                    continue
                if isinstance(v, str) and v.strip() == value.strip():
                    identity.append(f"{k}={value.strip()}")
        if identity:
            findings.add("LEDGER-CONFIG-RUN-IDENTITY",
                         f"the config map reproduces this row's own run identity in "
                         f"{', '.join(identity)}; DEF-3 excludes run identity under any key "
                         f"name, because a map that differs per run cannot be a duplicate key")
        floats = floats_in(child)
        if floats:
            findings.add("LEDGER-CONFIG-TYPE",
                         f"{', '.join(floats)} is a float; DEF-3 says integers are JSON integers, "
                         f"booleans are true/false and no value is a float, so two lanes "
                         f"cannot disagree on the same config's hash")
        want = config_sha_of(child)
        if recorded != want:
            shape = ("" if SHA256.match(recorded) else
                     " The recorded value is not a full lowercase sha256 at all.")
            findings.add("LEDGER-CONFIG-SHA",
                         f"config_sha {recorded or '(empty)'} is not the hash of the config map "
                         f"this row is admitted on. DEF-3: sha256 over canonical JSON (sorted "
                         f"keys, separators ',' and ':', UTF-8, no trailing newline) of the "
                         f"{len(canonical_config(child))}-byte map with keys "
                         f"{', '.join(sorted(child))} is {want}.{shape}")
        else:
            findings.note(f"NOTE {ID} config_sha {want[:12]}... is the hash of the "
                          f"{len(canonical_config(child))}-byte map with "
                          f"{len(child)} key(s): {', '.join(sorted(child))}")
    variable = (entry.get("variable") or "").strip()
    if child and parent is not None and variable != CONTROL:
        only_child = sorted(set(child) - set(parent))
        only_parent = sorted(set(parent) - set(child))
        if only_child or only_parent:
            findings.add("LEDGER-KEYSET",
                         f"the variant's config map and its parent {parent_sha} do not carry the "
                         f"same keys; only in the variant: {', '.join(only_child) or 'none'}; "
                         f"only in the parent: {', '.join(only_parent) or 'none'}. DEF-3: a "
                         f"variant carries the same key set as its parent, so the one variable "
                         f"is a change of value and not of shape")
    if parent is not None and parent_sha:
        want = config_sha_of(parent)
        if parent_sha != want:
            shape = ("" if SHA256.match(parent_sha) else
                     " The recorded parent_sha is not a full lowercase sha256 at all.")
            findings.add("LEDGER-PARENT-SHA",
                         f"parent_sha {parent_sha} is not the hash of the parent config map it "
                         f"resolves to: DEF-3's hash of that {len(canonical_config(parent))}-byte "
                         f"map is {want}. The diff is then computed against a map the entry "
                         f"does not name.{shape}")


def schema(entry, findings):
    for field in FIELDS:
        if field not in entry:
            findings.add("LEDGER-SCHEMA", f"entry has no `{field}`; the plan's row is "
                                          f"{', '.join(FIELDS)}")
            continue
        value = entry[field]
        if field == "artifact_sha256":
            if not isinstance(value, list):
                findings.add("LEDGER-SCHEMA", f"artifact_sha256 is {type(value).__name__}, "
                                              f"want a list")
                continue
            for i, item in enumerate(value):
                if not isinstance(item, str) or not SHA256.match(item):
                    findings.add("LEDGER-SCHEMA",
                                 f"artifact_sha256[{i}] is not a full lowercase sha256: {item!r}")
        elif not isinstance(value, str):
            findings.add("LEDGER-SCHEMA", f"{field} is {type(value).__name__}, want a string")
        elif field != "verdict" and not value.strip():
            findings.add("LEDGER-SCHEMA", f"{field} is empty")
    for field in ("config", "parent"):
        if field in entry and not isinstance(entry[field], dict):
            findings.add("LEDGER-SCHEMA", f"`{field}` is {type(entry[field]).__name__}, "
                                          f"want a mapping of config keys")


def duplicates(entry, ledger, findings):
    want = (entry.get("config_sha") or "").strip()
    if not want:
        return
    for n, row in ledger:
        if (row.get("config_sha") or "").strip() != want:
            continue
        verdict = (row.get("verdict") or "").strip()
        where = (f"{row.get('lane', '?')}/{row.get('run_id', '?')} at ledger line {n}")
        if verdict in TERMINAL:
            findings.add("LEDGER-DUP-EXISTING",
                         f"config_sha {want} is already recorded by {where} (verdict {verdict}); "
                         f"a duplicate of an existing entry is refused, not appended")
        else:
            if verdict and verdict not in TERMINAL:
                findings.note(f"NOTE {ID} ledger line {n} carries verdict {verdict!r}, which the "
                              f"plan does not name as terminal; counted as in flight")
            findings.add("LEDGER-DUP-INFLIGHT",
                         f"config_sha {want} is already in flight as {where} (verdict "
                         f"{verdict or 'none'}); a second in-flight row with the same config "
                         f"hash is a clone lane")


def resolve_configs(entry, lane_dir, ledger, findings):
    """The child and parent config maps, from wherever the lane recorded them."""
    child = config_of(entry)
    path = lane_dir / "config.json"
    if path.is_file():
        loaded = load_json(path, "config artefact", findings, "LEDGER-NO-CONFIG")
        recorded = loaded if isinstance(loaded, dict) else None
        if loaded is not None and recorded is None:
            findings.add("LEDGER-NO-CONFIG", f"{path} is not a JSON object of config keys")
        elif recorded is not None and child is not None and recorded != child:
            differ = sorted(k for k in set(recorded) | set(child)
                            if recorded.get(k) != child.get(k))
            findings.add("LEDGER-CONFIG-CONFLICT",
                         f"the entry carries a `config` mapping and the lane recorded "
                         f"{path.name}; they differ in {differ}. One of the two is not the "
                         f"config this row was admitted on")
        elif recorded is not None and child is None:
            child = recorded
    if child is None:
        findings.add("LEDGER-NO-CONFIG",
                     "the entry carries no `config` mapping and the lane recorded no "
                     "config.json; the diff the rule is about cannot be computed")

    parent = entry.get("parent") if isinstance(entry.get("parent"), dict) else None
    if parent is None:
        path = lane_dir / "parent.json"
        if path.is_file():
            loaded = load_json(path, "parent config artefact", findings, "LEDGER-PARENT-UNKNOWN")
            parent = loaded if isinstance(loaded, dict) else None
    parent_sha = (entry.get("parent_sha") or "").strip()
    if parent is None and parent_sha:
        for n, row in ledger:
            if (row.get("config_sha") or "").strip() == parent_sha:
                parent = config_of(row)
                if parent is not None:
                    break
    return child, parent, parent_sha


def one_variable(entry, child, parent, parent_sha, findings):
    variable = (entry.get("variable") or "").strip()
    if child is None:
        return
    if not variable:
        findings.add("LEDGER-VARIABLE-UNKNOWN", "variable is empty; a lane names the one "
                                                "variable it changes, or `control`")
        return
    if parent is None:
        if variable == CONTROL:
            findings.note(f"NOTE {ID} control row has no resolvable parent config "
                          f"(parent_sha {parent_sha or 'none'}); the plan exempts control from "
                          f"the diff rule, so it is admitted on the duplicate check alone")
            return
        findings.add("LEDGER-PARENT-UNKNOWN",
                     f"variable {variable!r} is a variant, but its parent config cannot be "
                     f"resolved: parent_sha {parent_sha or 'none'} matches no ledger entry, no "
                     f"`parent` mapping and no parent.json. A variant whose parent is unseen "
                     f"cannot be shown to change one key")
        return
    if variable != CONTROL and variable not in child and variable not in parent:
        findings.add("LEDGER-VARIABLE-UNKNOWN",
                     f"variable {variable!r} is a key in neither the entry's config nor its "
                     f"parent's; config keys are {', '.join(sorted(set(child) | set(parent)))}")
        return
    diff = sorted(k for k in set(child) | set(parent) if child.get(k) != parent.get(k))
    if variable == CONTROL:
        if diff:
            findings.note(f"NOTE {ID} control row differs from its parent in {diff}; the plan's "
                          f"admit() exempts `control` from the one-key rule, so this check "
                          f"admits it and row A8 is what pins the control config")
        return
    if not diff:
        findings.add("LEDGER-DIFF-NONE",
                     f"config is identical to parent {parent_sha} in every key; variable "
                     f"{variable!r} changed nothing, so this row is a clone of its parent")
    elif len(diff) > 1:
        findings.add("LEDGER-DIFF-MULTI",
                     f"config differs from parent {parent_sha} in {len(diff)} keys {diff}; "
                     f"exactly one named variable may differ")
    elif diff != [variable]:
        findings.add("LEDGER-DIFF-OTHER",
                     f"config differs from parent {parent_sha} in {diff[0]!r}, but the entry "
                     f"names {variable!r} as its variable; the row is mislabelled")


def main(argv):
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("lane_dir", nargs="?")
    ap.add_argument("--ledger", default=None)
    ap.add_argument("--entry", default=None)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("-h", "--help", action="store_true")
    args, unknown = ap.parse_known_args(argv)
    if args.help:
        print(__doc__)
        return 0
    if unknown:
        print(f"FATAL {ID} LEDGER-ARGS unknown argument(s): {' '.join(unknown)}", file=sys.stderr)
        return 2
    if not args.lane_dir:
        print(f"FATAL {ID} LEDGER-ARGS no lane directory given", file=sys.stderr)
        return 2
    lane_dir = Path(args.lane_dir).resolve()
    if not lane_dir.is_dir():
        print(f"FATAL {ID} LEDGER-ARGS {lane_dir} is not a directory", file=sys.stderr)
        return 2

    findings = Findings()
    ledger_path = find_ledger(lane_dir, args.ledger)
    ledger = load_ledger(ledger_path, findings)
    if ledger is None:
        if not findings.items:
            findings.add("LEDGER-MISSING", f"no ledger at {ledger_path}; there is nothing to "
                                           f"admit a row against")
        sys.stdout.flush()
        report(findings, None, args.json)
        return 2

    entry_path = Path(args.entry) if args.entry else lane_dir / "ledger-entry.json"
    entry = load_json(entry_path, "proposed entry", findings, "LEDGER-ENTRY-MISSING")
    if not isinstance(entry, dict):
        if entry is not None:
            findings.add("LEDGER-ENTRY-MISSING", f"{entry_path} is not a JSON object")
        report(findings, None, args.json)
        return 2

    schema(entry, findings)
    duplicates(entry, ledger, findings)
    child, parent, parent_sha = resolve_configs(entry, lane_dir, ledger, findings)
    config_definition(entry, child, parent, parent_sha, findings)
    one_variable(entry, child, parent, parent_sha, findings)

    if not args.json:
        for line in findings.notes:
            print(line)
        sys.stdout.flush()
    if findings.items:
        report(findings, entry, args.json)
        return 1
    lane = entry.get("lane", "?")
    run = entry.get("run_id", "?")
    variable = entry.get("variable", "?")
    if args.json:
        print(json.dumps({"id": ID, "admitted": True, "lane": lane, "run_id": run,
                          "variable": variable, "config_sha": entry.get("config_sha"),
                          "config_sha_recomputed": (config_sha_of(child)
                                                    if child is not None else None),
                          "config_keys": (sorted(child) if child is not None else None),
                          "ledger_rows": len(ledger), "notes": findings.notes}, indent=2))
        return 0
    bound = (f" (= sha256 of the {len(canonical_config(child))}-byte map with "
             f"{len(child)} key(s))" if child is not None else "")
    print(f"PASS {ID} admit {lane}/{run} variable={variable} "
          f"config_sha={entry.get('config_sha', '?')}{bound} against {len(ledger)} ledger row(s)")
    return 0


def report(findings, entry, as_json):
    if as_json:
        print(json.dumps({"id": ID,
                          "admitted": False,
                          "findings": [{"code": c, "detail": d} for c, d in findings.items],
                          "notes": findings.notes}, indent=2))
        return
    for code, detail in findings.items:
        print(f"FATAL {ID} {code} {detail}", file=sys.stderr)
    named = ", ".join(sorted({c for c, _ in findings.items}))
    print(f"{ID}: refused ({named})", file=sys.stderr)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
