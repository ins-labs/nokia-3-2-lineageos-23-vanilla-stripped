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
  6. the map carries DEF-3's included keys and only those, and each of
     them is the value the dispatch record shows was dispatched           LEDGER-CONFIG-KEY-UNKNOWN,
                                                                         LEDGER-DISPATCH-UNBOUND,
                                                                         LEDGER-DISPATCH-UNPARSEABLE,
                                                                         LEDGER-DISPATCH-AMBIGUOUS,
                                                                         LEDGER-DISPATCH-MISMATCH,
                                                                         LEDGER-DISPATCH-KEY-MISSING,
                                                                         LEDGER-DISPATCH-KEY-UNBOUND

Usage:
  checks/check_ledger_admit.py <lane-dir> [--ledger PATH] [--entry PATH] [--dispatch PATH] [--json]

  <lane-dir> is the lane's output directory. Defaults inside it:
    ledger-entry.json   the entry the lane proposes to append
    ledger.jsonl        the ledger as it stands (also tried: state/attempts.jsonl)
    config.json         the lane's config map, if the entry does not carry `config` inline
    parent.json         the parent entry's config map, if it is not resolvable from the ledger
    qemu-cmdline.txt    the dispatch record: the argv `scripts/vm.sh` writes before QEMU starts
                        (also tried: out-*/qemu-cmdline.txt); --dispatch names it explicitly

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

    DEF-3's included side is a closed vocabulary, and the check refuses outside it
    (LEDGER-CONFIG-KEY-UNKNOWN). The literal key names come from DEF-3's own list and its own
    examples: `qemu.machine`, `qemu.cpu`, `qemu.smp`, `qemu.mem_mb`, `qemu.accel`,
    `qemu.devices`, `qemu.hostfwd`, `qemu.vnc`; `harness.commit`, `harness.stage`;
    `image.digest`, `image.commit`; `capture.size`; `doom.boot_s`, `doom.settle_s`,
    `doom.cap_s`; and the four `guest.` families the definition names - `guest.rc.<name>` for
    guest rc lines, `guest.prop.<name>` for guest props (DEF-3's own `guest.prop.ro.vndk.version`
    is one of these), `guest.setting.<name>` for `settings put` keys and
    `guest.package.<name>` for packages disabled. Every key is a dotted lower-case path, which
    is also checked; a leaf under a `guest.` family is the guest's own name, so that part of the
    vocabulary is closed at the family, not at the leaf, and the docstring says so rather than
    pretending a closed list of guest property names exists in this repository.

    Whether the map is the config the lane actually dispatched is decided from the dispatch
    record, not from the map: `scripts/vm.sh` writes the exact QEMU argv to
    `$OUT/qemu-cmdline.txt` one line before QEMU starts, and every value DEF-3 lists under QEMU
    is read out of it and compared with the map (LEDGER-DISPATCH-MISMATCH), with a decided key
    the map omits refused (LEDGER-DISPATCH-KEY-MISSING, because DEF-3 records what was
    dispatched, never a default) and a map with no record at all refused
    (LEDGER-DISPATCH-UNBOUND). That is row A8's "vs dispatched inputs", for the half of A8 a
    record exists for.

    The ordering that follows is deliberate, not an accident of where the file is written. The
    argv is the first point at which the configuration is knowable at all, so admission before it
    would be admission to a claim rather than to a fact. A7 wants the row in the ledger before the
    run, and a row admitted once the argv exists but before QEMU starts is in the ledger before
    the run does anything: the record is written one line before the guest boots, so nothing the
    run produces can arrive before the row is admitted. An earlier dispatch record is therefore
    not needed and should not be invented; what would be needed to admit earlier is a claim, which
    is what A7 exists to keep out of the ledger.

    What it still does not decide, and refuses instead of admitting on a weaker property: the
    DEF-3 categories no lane artefact records today - `harness.commit`, `harness.stage`,
    `image.digest`, `image.commit`, `capture.size`, `doom.*` and the `guest.*` families. A map
    carrying one of them is refused (LEDGER-DISPATCH-KEY-UNBOUND) and the refusal names the
    artefact that would have to exist, because admitting it would be admitting a value on the
    row's own word. A8's `ramfb 1280x800` half is one of these: the argv proves the ramfb device
    and proves nothing about the 1280x800 capture size.
  - Which `verdict` values are terminal. DEF-4 settles it: PASS, FAIL, INFRA_FAIL,
    STALLED_PIPE and LOG_BRANCH_STALLED are the closed set, and empty or absent is the one other
    permitted state. Anything else is treated as still in flight, which refuses more rather than
    less, and prints a NOTE naming the unrecognised value.
  - Whether a `variable: control` row may differ from its parent. The plan's own code exempts
    control from the diff rule (section 9.1), so this check admits it and prints the diff as a
    NOTE. What the control map must contain is not asserted here either: the check binds the map
    to the dispatch record, so a control row is admitted when its map is the config the argv
    shows, and refused when it is not.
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

# DEF-3's included side, as literal key names. Every entry is (kind, source), where `kind` is the
# JSON shape DEF-3 permits for that setting and `source` is where the dispatched value is read
# from. ARGV is the lane's own QEMU argv record (`scripts/vm.sh` writes `$OUT/qemu-cmdline.txt`
# before QEMU starts); anything else is a string naming the artefact that does not exist yet, and
# a map key whose source is that string is refused rather than admitted on the row's own word.
ARGV = "argv"
DEF3_INCLUDED = {
    # QEMU machine/cpu/smp/mem/accel/devices/hostfwd/VNC - DEF-3's own list, DEF-3's own
    # `qemu.mem_mb` example.
    "qemu.machine": ("scalar", ARGV),
    "qemu.cpu": ("scalar", ARGV),
    "qemu.smp": ("int", ARGV),
    "qemu.mem_mb": ("int", ARGV),
    "qemu.accel": ("scalar", ARGV),
    "qemu.devices": ("list", ARGV),
    "qemu.hostfwd": ("list", ARGV),
    "qemu.vnc": ("scalar", ARGV),
    # harness commit and stage. The dispatch checks the harness out, but nothing the lane writes
    # records which commit or which stage it ran; the argv does not carry either.
    "harness.commit": ("scalar", "a lane artefact naming the harness commit the pass ran, which "
                                  "none records today (the checkout pin lives in the workflow)"),
    "harness.stage": ("scalar", "a lane artefact naming the harness stage the pass ran, which "
                                 "none records today (the workflow passes it as an argument)"),
    # image digest / commit. DEF-3: `commit_sha` as a ledger column is excluded; a pin belongs in
    # the map as `image.commit`.
    "image.digest": ("scalar", "a record of the image the flash step wrote, which no lane "
                                "artefact carries today (the flash step prints none)"),
    "image.commit": ("scalar", "a record of the source commit the image was built from, which no "
                                "lane artefact carries today"),
    # capture size. A8's `ramfb 1280x800` half.
    "capture.size": ("scalar", "a record of the captured framebuffer's size, which no lane "
                                "artefact carries today (win-capture.sh keeps the PNG, not its "
                                "dimensions)"),
    # doom timings. A9's boot 900 s, settle +1800 s, cap 2700 s.
    "doom.boot_s": ("int", "a record of the boot budget the pass ran with, which no lane artefact "
                            "carries today (STAGE_*_BOOT lives in the workflow env and the pass "
                            "log)"),
    "doom.settle_s": ("int", "a record of the settle budget the pass ran with, which no lane "
                              "artefact carries today (SETTLE_S lives in the pass's own "
                              "environment)"),
    "doom.cap_s": ("int", "a record of the cap the pass ran under, which no lane artefact "
                           "carries today"),
}
# The four families DEF-3 names without enumerating their leaves: guest rc lines, guest props,
# `settings put` keys, packages disabled. Closed at the family, open at the leaf, because the
# leaf is the guest's own name and this repository has no list of them.
DEF3_INCLUDED_FAMILIES = (
    ("guest.rc.", "scalar", "a record of the rc lines the pass pushed, which no lane artefact "
                            "carries today"),
    ("guest.prop.", "scalar", "a record of the properties the pass set, which no lane artefact "
                              "carries today"),
    ("guest.setting.", "scalar", "a record of the `settings put` keys the pass wrote, which no "
                                 "lane artefact carries today"),
    ("guest.package.", "bool", "a record of the packages the pass disabled, which no lane "
                               "artefact carries today"),
)
# DEF-3: "named by its dotted lower-case path". One leading segment, then one or more dotted
# segments, digits and underscores allowed inside a segment.
DEF3_KEY = re.compile(r"^[a-z][a-z0-9_]*(?:\.[a-z0-9_]+)+$")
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

    `ensure_ascii=True` is DEF-3's own `json.dumps` call, byte for byte, so this check and the
    definition cannot drift on a non-ASCII value: with `ensure_ascii=False` a map holding one
    hashes to something the definition does not name.

    Types are part of the value, because JSON keeps them: `8192` and `"8192"` are different maps
    and hash differently, which is the point of hashing the map rather than a rendering of it.
    """
    return json.dumps(config, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True).encode("utf-8")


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


def vocabulary_of(key):
    """(kind, source) for a key DEF-3 includes, or (None, None) for one it does not.

    `source` is ARGV when the dispatched value is in the lane's own QEMU argv record, and a
    sentence naming the artefact that would have to exist when it is not.
    """
    if key in DEF3_INCLUDED:
        return DEF3_INCLUDED[key]
    for prefix, kind, source in DEF3_INCLUDED_FAMILIES:
        if key.startswith(prefix) and len(key) > len(prefix):
            return kind, source
    return None, None


def check_vocabulary(config, what, findings):
    """DEF-3's included side, enforced as a closed vocabulary.

    Returns the keys DEF-3 includes but no lane artefact decides. The caller reports those only
    when a dispatch record exists: without one the refusal is the missing record, and printing a
    second finding per key would say the same thing once per key.
    """
    unbound = []
    for key in sorted(config):
        value = config[key]
        if key in DEF3_EXCLUDED:
            # Refused by name as an excluded key already; calling it an unknown key as well would
            # be the same fault counted twice.
            continue
        if not DEF3_KEY.match(key):
            findings.add("LEDGER-CONFIG-KEY-UNKNOWN",
                         f"{what} carries {key!r}, which is not a dotted lower-case path; DEF-3 names "
                         f"every key by its dotted lower-case path (`qemu.mem_mb`, "
                         f"`guest.prop.ro.vndk.version`)")
            continue
        kind, source = vocabulary_of(key)
        if kind is None:
            findings.add("LEDGER-CONFIG-KEY-UNKNOWN",
                         f"{what} carries {key!r}, which is not on DEF-3's included side. Included: "
                         f"{', '.join(sorted(DEF3_INCLUDED))}, and the families "
                         f"{', '.join(p + '<name>' for p, _, _ in DEF3_INCLUDED_FAMILIES)}. A key "
                         f"outside that list is not a dispatch setting the definition knows, so a "
                         f"map carrying it hashes a config DEF-3 does not describe")
            continue
        if kind == "list":
            if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
                findings.add("LEDGER-CONFIG-TYPE",
                             f"{key} is {type(value).__name__}, want an ordered list of strings; "
                             f"DEF-3: a list only where the definition names an ordered list, and "
                             f"it keeps its execution order")
        elif kind == "int":
            if not isinstance(value, int) or isinstance(value, bool):
                findings.add("LEDGER-CONFIG-TYPE",
                             f"{key} is {type(value).__name__}, want a JSON integer; DEF-3: "
                             f"integers as JSON integers, `8192` and not `\"8192\"`")
        elif kind == "bool":
            if not isinstance(value, bool):
                findings.add("LEDGER-CONFIG-TYPE",
                             f"{key} is {type(value).__name__}, want true/false; DEF-3: booleans as "
                             f"`true`/`false`, not `\"on\"`/`\"off\"`")
        elif isinstance(value, (dict, list)):
            findings.add("LEDGER-CONFIG-TYPE",
                         f"{key} is a {type(value).__name__}, want a scalar; DEF-3: string keys, "
                         f"scalar values, a list only where the definition names one")
        if source is not ARGV:
            unbound.append(key)
    return unbound


# Flags whose value this check does not read. Skipping the pair keeps a value that looks like a
# flag (`-append "console=ttyAMA0"`) from being read as one.
DISPATCH_SKIP = ("-drive", "-serial", "-chardev", "-monitor", "-pidfile", "-virtfs",
                 "-audiodev", "-append", "-kernel", "-initrd", "-qmp", "-display", "-spice",
                 "-name", "-uuid")
DISPATCH_SINGLE = {"-machine": "qemu.machine", "-cpu": "qemu.cpu", "-accel": "qemu.accel",
                   "-vnc": "qemu.vnc"}


def find_dispatch(lane_dir, explicit, findings):
    """The lane's own dispatch record, or None with the refusal already recorded.

    `scripts/vm.sh` writes the exact argv to `$OUT/qemu-cmdline.txt` immediately before QEMU
    starts, so the record exists from the moment the dispatch is fixed: admission can happen at
    dispatch, one line before the guest boots, and a row proposed before the pass has built its
    argv has nothing to be admitted on.
    """
    if explicit:
        path = Path(explicit)
        if not path.is_file():
            findings.add("LEDGER-DISPATCH-UNBOUND",
                         f"the dispatch record named with --dispatch, {path}, does not exist")
            return None
        return path
    candidates = [lane_dir / "qemu-cmdline.txt"] + sorted(lane_dir.glob("out-*/qemu-cmdline.txt"))
    found = [p for p in candidates if p.is_file()]
    if not found:
        findings.add("LEDGER-DISPATCH-UNBOUND",
                     f"no dispatch record in {lane_dir}: without one this check can only prove the "
                     f"map hashes to the string the row records, never that it is the config the "
                     f"lane dispatched, which is what A8 says. The artefact that has to exist is "
                     f"qemu-cmdline.txt in the lane's out directory - scripts/vm.sh already writes "
                     f"it, one line before QEMU starts - so a row is admitted at dispatch, once the "
                     f"argv is fixed, and not before")
        return None
    if len(found) > 1:
        texts = {}
        for path in found:
            try:
                texts[path] = path.read_text(encoding="utf-8")
            except OSError as exc:
                findings.add("LEDGER-DISPATCH-UNPARSEABLE", f"{path}: {exc}")
                return None
        if len(set(texts.values())) > 1:
            findings.add("LEDGER-DISPATCH-AMBIGUOUS",
                         f"{len(found)} dispatch records disagree and the lane dir does not say "
                         f"which pass it is: {', '.join(str(p) for p in found)}")
            return None
    return found[0]


def read_argv(path, findings):
    """The argv as a list, one argument per line, up to the `joined:` line vm.sh appends."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        findings.add("LEDGER-DISPATCH-UNPARSEABLE", f"{path}: {exc}")
        return None
    argv = []
    for line in text.split("\n"):
        line = line.rstrip("\r")
        if line.startswith("joined:"):
            break
        if not line.strip():
            continue
        argv.append(line)
    if not argv:
        findings.add("LEDGER-DISPATCH-UNPARSEABLE",
                     f"{path} carries no argv. scripts/vm.sh writes one argument per line and then "
                     f"a `joined:` line; a file with only the joined form cannot be read back into "
                     f"arguments without guessing at the quoting")
        return None
    return argv


def dispatch_map(argv, where, findings):
    """The dispatch settings DEF-3 lists under QEMU, read out of the argv the lane ran."""
    out, devices, hostfwd = {}, [], []
    i = 0
    while i < len(argv):
        tok = argv[i]
        if tok in DISPATCH_SINGLE or tok in ("-m", "-smp", "-device", "-netdev"):
            if i + 1 >= len(argv):
                findings.add("LEDGER-DISPATCH-UNPARSEABLE",
                             f"{where}: {tok} is the last argument and has no value")
                return None
            value = argv[i + 1]
            if tok in DISPATCH_SINGLE:
                key = DISPATCH_SINGLE[tok]
                if key in out:
                    findings.add("LEDGER-DISPATCH-UNPARSEABLE",
                                 f"{where}: {tok} appears twice ({out[key]!r} then {value!r}); one "
                                 f"dispatch setting cannot have two values")
                    return None
                out[key] = value
            elif tok in ("-m", "-smp"):
                key = "qemu.mem_mb" if tok == "-m" else "qemu.smp"
                if not re.fullmatch(r"[0-9]+", value):
                    findings.add("LEDGER-DISPATCH-UNPARSEABLE",
                                 f"{where}: {tok} {value!r} is not an integer; DEF-3 says integers "
                                 f"are JSON integers, so the record has to carry a number")
                    return None
                out[key] = int(value)
            elif tok == "-device":
                devices.append(value)
            else:
                for match in re.finditer(r"(?:^|,)hostfwd=([^,]*)", value):
                    hostfwd.append(match.group(1))
            i += 2
            continue
        if tok in DISPATCH_SKIP:
            i += 2
            continue
        i += 1
    out["qemu.devices"] = devices
    out["qemu.hostfwd"] = hostfwd
    return out


def bind_dispatch(config, dispatch, where, record, findings):
    """Row A8's "vs dispatched inputs": the map against the argv the lane actually ran."""
    for key in sorted(config):
        kind, source = vocabulary_of(key)
        if source is not ARGV:
            continue
        if key not in dispatch:
            findings.add("LEDGER-DISPATCH-KEY-UNBOUND",
                         f"{where} carries {key}, but the dispatch record {record} does not fix it "
                         f"(no {[f for f, k in DISPATCH_SINGLE.items() if k == key] or [key]} that "
                         f"sets it), so the value is the row's word and not the dispatch's")
            continue
        if config[key] != dispatch[key]:
            findings.add("LEDGER-DISPATCH-MISMATCH",
                         f"{key} is {config[key]!r} in {where} and {dispatch[key]!r} in the dispatch "
                         f"record {record}. The map is not the config this lane dispatched")
    for key in sorted(dispatch):
        if key not in config:
            findings.add("LEDGER-DISPATCH-KEY-MISSING",
                         f"the dispatch record {record} fixes {key}={dispatch[key]!r} and {where} "
                         f"omits it; DEF-3: a key absent from the map is not a key at its default, "
                         f"the map records what was dispatched")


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
    ap.add_argument("--dispatch", default=None)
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
    dispatch, record = None, None
    if child:
        unbound = check_vocabulary(child, "the config map", findings)
        if parent is not None:
            check_vocabulary(parent, f"the parent config map {parent_sha}", findings)
        record = find_dispatch(lane_dir, args.dispatch, findings)
        if record is not None:
            argv = read_argv(record, findings)
            if argv is not None:
                dispatch = dispatch_map(argv, str(record), findings)
            if dispatch is not None:
                for key in unbound:
                    kind, source = vocabulary_of(key)
                    findings.add("LEDGER-DISPATCH-KEY-UNBOUND",
                                 f"the config map carries {key}, and DEF-3 includes it, but nothing "
                                 f"in the lane's artefacts records the dispatched value: it would "
                                 f"have to be {source}. Admitting it would admit a value on the "
                                 f"row's own word")
                bind_dispatch(child, dispatch, "the config map", record, findings)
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
                          "dispatch_record": (str(record) if record is not None else None),
                          "dispatch_keys": (sorted(dispatch) if dispatch is not None else None),
                          "ledger_rows": len(ledger), "notes": findings.notes}, indent=2))
        return 0
    bound = (f" (= sha256 of the {len(canonical_config(child))}-byte map with "
             f"{len(child)} key(s))" if child is not None else "")
    print(f"PASS {ID} admit {lane}/{run} variable={variable} "
          f"config_sha={entry.get('config_sha', '?')}{bound} against {len(ledger)} ledger row(s)")
    if dispatch is not None:
        print(f"NOTE {ID} every key the map carries under QEMU is the value in {record}"
              f" ({', '.join(sorted(dispatch))})")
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
