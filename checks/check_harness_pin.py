#!/usr/bin/env python3
"""CHK-HARNESS-PIN: the harness pin is the recorded baseline, and a pin bump cannot be partial.

Plan row A11 (`moos-labs/gsi-boot-review`, RULES.md at 45a62d4):

  "Harness pin = recorded baseline; pin bump is its own variable, never bundled with dispatch fix"

The plan names no artefact, so this check reads the tree and says here what it reads:

  scripts/pins.env                the recorded baseline: every input the harness downloads, as a
                                  URL, a size and a sha256, under a family prefix (GSI_ASSET, VM,
                                  FIRMWARE_DEB, TEST_APK)
  .github/workflows/harness.yml   the harness dispatch
  .github/workflows/boot-test.yml the lane dispatch
  scripts/run-pass.sh             the pass
  scripts/strip.sh                the strip

What it decides, and why each decision is A11 rather than a lint:

  A11 has two halves, and this check decides both on a tree:

  1. "Pin = recorded baseline." Every pin literal in the files above - a 64-hex sha256, a
     download URL, or the firmware version string - must be a value the record holds. A literal
     that disagrees is a pin that has drifted from the baseline, which is the failure A11 exists
     for: a lane running an input nobody recorded. A literal that agrees is a second copy, not
     drift; it is reported, because it is a place a bump can be missed.

  2. "A pin bump is its own variable, never bundled with a dispatch fix." A bump edits the
     record; every consumer that carries its own copy then disagrees with the record until it is
     edited too, so a bump cannot land half-done and still pass. A dispatch may name the firmware
     version, and only the recorded one: the input's default is resolved, and a default that is
     empty or not the baseline is refused, because a dispatch that names nothing would then
     install whatever the distro ships. What this check cannot see is a commit boundary - it is
     handed a tree, not a range - so it does not claim to prove no commit ever bundled a bump
     with a dispatch change. It proves the condition that makes a partial bump fail loudly.

  A consumer's own definitions are read as aliases when their value is a recorded value, and an
  input-derived definition resolves to that input's default. So a workflow that writes
  `FIRMWARE_PIN: "2024.02-2ubuntu0.10"` and builds the URL from `${FIRMWARE_PIN}` is resolved to
  the recorded URL rather than refused for using its own name.

Codes:

  PIN-BASELINE-TRIPLE     a pin family is missing its URL, SIZE or SHA256
  PIN-BASELINE-DUPLICATE  a key is assigned twice in pins.env
  PIN-BASELINE-SHAPE      a *_SHA256 is not 64 lowercase hex, or a *_SIZE is not a positive integer
  PIN-LITERAL-DRIFT       a sha256 literal in a consumer is not a recorded pin
  PIN-URL-DRIFT           a download URL, after its variables resolve, is not a recorded URL
  PIN-URL-UNKNOWN-VAR     a download URL references a variable that resolves to nothing recorded
  PIN-INPUT-UNPINNED      a pin-shaped dispatch input defaults to nothing, so a dispatch that
                          names nothing downloads an input the record does not hold
  PIN-VERSION-DRIFT       a version literal in a consumer is not the recorded version
  PIN-NOT-SOURCED         a consumer reads a recorded pin by name, defines it nowhere, and does
                          not source the record, so at run time the value would be empty

What this check cannot decide, stated rather than papered over:

  - Whether the recorded value is the value that was actually downloaded and flashed. It compares
    a tree with its own record; a lane that records a pin and downloads something else is caught
    by the pass's own `sha256sum -c`, not here.
  - Commit boundaries, as above.
  - A pin a lane obtains from somewhere this check does not read (a secret, an asset resolved at
    run time). Those are not in the record, and the row's reading is that they should be.

Usage:
  checks/check_harness_pin.py [--root DIR] [--json]

Exit 0 when the record is complete and no consumer disagrees with it, 1 with one
`FATAL CHK-HARNESS-PIN <CODE> ...` line per disagreement, 2 when the check cannot run (no record,
bad flags).
"""
import argparse
import json
import re
import sys
from pathlib import Path

ID = "CHK-HARNESS-PIN"

BASELINE = "scripts/pins.env"

# path -> the string that proves this file reads the record
CONSUMERS = {
    ".github/workflows/harness.yml": "source scripts/pins.env",
    ".github/workflows/boot-test.yml": "source scripts/pins.env",
    "scripts/run-pass.sh": "source ./pins.env",
    "scripts/strip.sh": "source ./pins.env",
}

# A pin is a URL, a size and a hash. A family with any of them must have all three.
FAMILIES = ("GSI_ASSET", "VM", "FIRMWARE_DEB", "TEST_APK")
TRIPLE = ("_URL", "_SIZE", "_SHA256")

HEX64 = re.compile(r"\b[0-9a-f]{64}\b")
DOWNLOAD_URL = re.compile(r"https?://[^\s\"'`)]+\.(?:xz|zip|apk|deb|img)\b")
VAR = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}|\$([A-Za-z_][A-Za-z0-9_]*)")
# The firmware version shape: 2024.02-2ubuntu0.10 and its neighbours.
VERSION = re.compile(r"\b\d{4}\.\d{2}-\d+ubuntu[\w.]*")
# A consumer's own definition: `NAME: "value"` / `NAME=value`, or `NAME: ${{ inputs.x }}`.
DEFINITION = re.compile(
    r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*[:=]\s*(?:\$\{\{\s*inputs\.([A-Za-z0-9_]+)\s*\}\}"
    r"|[\"']?([^\"'\s#]+)[\"']?)\s*$",
    re.MULTILINE)


class Findings:
    def __init__(self):
        self.items = []
        self.notes = []

    def add(self, code, detail):
        self.items.append((code, detail))

    def note(self, line):
        self.notes.append(line)


def read_env(path):
    """KEY=VALUE lines. A trailing `# comment` is stripped only when the value is unquoted."""
    values = {}
    duplicates = []
    for n, raw in enumerate(path.read_text(encoding="utf-8").split("\n"), 1):
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        else:
            value = value.split(" #", 1)[0].strip()
        if key in values:
            duplicates.append((key, n))
        values[key] = value
    return values, duplicates


def check_baseline(values, findings):
    for key, value in values.items():
        if key.endswith("_SHA256") and not re.fullmatch(r"[0-9a-f]{64}", value):
            findings.add("PIN-BASELINE-SHAPE",
                         f"{BASELINE}:{key} is not a 64-character lowercase sha256: {value[:80]!r}")
        if key.endswith("_SIZE") and not re.fullmatch(r"[1-9][0-9]*", value):
            findings.add("PIN-BASELINE-SHAPE",
                         f"{BASELINE}:{key} is not a positive integer of bytes: {value[:80]!r}")
    for family in FAMILIES:
        present = [suffix for suffix in TRIPLE if f"{family}{suffix}" in values]
        if not present:
            continue
        missing = [suffix for suffix in TRIPLE if f"{family}{suffix}" not in values]
        if missing:
            findings.add("PIN-BASELINE-TRIPLE",
                         f"{BASELINE} records {family}{present[0]} but no "
                         f"{', '.join(family + m for m in missing)}: a pin without its size and "
                         f"hash is not a recorded baseline, because nothing can be checked "
                         f"against it")


def input_defaults(text):
    """`workflow_dispatch.inputs.<name>.default`, read textually: what a dispatch gets when it
    names nothing. An input with no default line, or an empty one, pins nothing at all."""
    defaults = {}
    lines = text.split("\n")
    in_inputs = False
    name = None
    for line in lines:
        if re.match(r"^\s*inputs:\s*$", line):
            in_inputs = True
            continue
        if not in_inputs:
            continue
        if line.strip() and not line.startswith("      "):
            in_inputs = False
            name = None
            continue
        m = re.match(r"^ {6}([A-Za-z_][A-Za-z0-9_]*):\s*$", line)
        if m:
            name = m.group(1)
            defaults.setdefault(name, "")
            continue
        m = re.match(r"^\s+default:\s*(.+?)\s*$", line)
        if m and name:
            value = m.group(1).strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            defaults[name] = value
    return defaults


def definitions(text):
    """The consumer's own definitions: name -> ("input", input name) or ("literal", value)."""
    defs = {}
    for m in DEFINITION.finditer(text):
        name = m.group(1)
        if m.group(2):
            defs[name] = ("input", m.group(2))
        else:
            defs[name] = ("literal", m.group(3))
    return defs


def resolve(name, defs, inputs):
    """A variable in a consumer: its own definition, else an input's default, else None."""
    if name not in defs:
        return None
    kind, value = defs[name]
    if kind == "input":
        return inputs.get(value, "")
    return value


def substitute(url, values, defs, inputs):
    """The record's values in place of the shell variables a consumer writes a URL with."""
    unknown = []
    unpinned = []

    def repl(match):
        name = match.group(1) or match.group(2)
        if name in values:
            return values[name]
        got = resolve(name, defs, inputs)
        if got is None:
            unknown.append(name)
            return match.group(0)
        if got == "":
            unpinned.append(name)
            return match.group(0)
        return got

    return VAR.sub(repl, url), unknown, unpinned


def check_consumer(root, rel, marker, values, findings):
    path = root / rel
    if not path.is_file():
        findings.add("PIN-NOT-SOURCED",
                     f"{rel} is named as a pin consumer but is not in the tree; a consumer that "
                     f"cannot be read cannot be shown to read the record")
        return 0, 0, 0, 0
    text = path.read_text(encoding="utf-8", errors="replace")
    defs = definitions(text)
    inputs = input_defaults(text)
    sources_record = marker in text
    recorded = {v for v in values.values() if v}
    recorded_hashes = {v for k, v in values.items() if k.endswith("_SHA256")}
    recorded_urls = {v for k, v in values.items() if k.endswith("_URL")}
    recorded_versions = {v for k, v in values.items() if k.endswith("_VERSION")}

    for key in sorted(values):
        if re.search(r"\$\{" + re.escape(key) + r"\}|\$" + re.escape(key) + r"\b", text) \
                and key not in defs and not sources_record:
            findings.add("PIN-NOT-SOURCED",
                         f"{rel} reads ${key} but defines it nowhere and does not `{marker}`: at "
                         f"run time that variable is empty, and the pin the lane would run is no "
                         f"pin at all")

    hashes = urls = versions = 0
    copies = []
    for match in HEX64.finditer(text):
        hashes += 1
        if match.group(0) not in recorded_hashes:
            line = text.count("\n", 0, match.start()) + 1
            findings.add("PIN-LITERAL-DRIFT",
                         f"{rel}:{line} carries sha256 {match.group(0)[:16]}... which is not a "
                         f"recorded pin; a pin that disagrees with the baseline is a lane running "
                         f"an input nobody recorded")
        else:
            copies.append(f"sha256 {match.group(0)[:12]}...")
    for match in DOWNLOAD_URL.finditer(text):
        urls += 1
        literal, unknown, unpinned = substitute(match.group(0), values, defs, inputs)
        line = text.count("\n", 0, match.start()) + 1
        if unpinned:
            findings.add("PIN-INPUT-UNPINNED",
                         f"{rel}:{line} builds {match.group(0)[:100]} from "
                         f"{', '.join(sorted(set(unpinned)))}, whose default is empty: a dispatch "
                         f"that names nothing would download an input the record does not hold, "
                         f"which is A11's baseline missing from the lane")
        elif unknown:
            findings.add("PIN-URL-UNKNOWN-VAR",
                         f"{rel}:{line} builds {match.group(0)[:100]} from "
                         f"{', '.join(sorted(set(unknown)))}, which is neither recorded in "
                         f"{BASELINE} nor defined in this file as a recorded value")
        elif literal not in recorded_urls:
            findings.add("PIN-URL-DRIFT",
                         f"{rel}:{line} downloads {literal[:120]}, which is not a recorded pin")
        else:
            copies.append(f"url {literal.rsplit('/', 1)[-1][:40]}")
    for match in VERSION.finditer(text):
        versions += 1
        if match.group(0) not in recorded_versions:
            line = text.count("\n", 0, match.start()) + 1
            findings.add("PIN-VERSION-DRIFT",
                         f"{rel}:{line} names version {match.group(0)}, and the record's version "
                         f"is {', '.join(sorted(recorded_versions)) or 'none'}; a dispatch that "
                         f"names a version the record does not hold is a pin bump outside the "
                         f"baseline")
        else:
            copies.append(f"version {match.group(0)}")
    if copies and not sources_record:
        findings.note(f"NOTE {ID} {rel} carries its own copy of {len(copies)} pin(s) "
                      f"({', '.join(copies[:4])}{', ...' if len(copies) > 4 else ''}) instead of "
                      f"sourcing the record: a bump must edit it too, and this check refuses the "
                      f"bump until it does")
    return hashes, urls, versions, len(copies)


def main(argv):
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("--root")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("-h", "--help", action="store_true")
    args, unknown = ap.parse_known_args(argv)
    if args.help:
        print(__doc__)
        return 0
    if unknown:
        print(f"FATAL {ID} PIN-ARGS unknown argument(s): {' '.join(unknown)}", file=sys.stderr)
        return 2

    root = Path(args.root).resolve() if args.root else Path(__file__).resolve().parents[1]
    baseline = root / BASELINE
    if not baseline.is_file():
        print(f"FATAL {ID} PIN-ARGS {baseline} is not in the tree: A11's recorded baseline is "
              f"missing", file=sys.stderr)
        return 2

    findings = Findings()
    values, duplicates = read_env(baseline)
    for key, line in duplicates:
        findings.add("PIN-BASELINE-DUPLICATE",
                     f"{BASELINE}:{line} assigns {key} again; two values for one pin is a record "
                     f"that cannot say which one a lane ran")
    check_baseline(values, findings)

    print(f"baseline: {BASELINE}, {len(values)} recorded values, {len(FAMILIES)} pin families "
          f"({', '.join(FAMILIES)})")
    print(f"pins:     {sum(1 for k in values if k.endswith('_SHA256'))} sha256, "
          f"{sum(1 for k in values if k.endswith('_URL'))} urls, "
          f"{sum(1 for k in values if k.endswith('_VERSION'))} versions")
    for rel, marker in sorted(CONSUMERS.items()):
        hashes, urls, versions, copies = check_consumer(root, rel, marker, values, findings)
        print(f"consumer: {rel}: {hashes} sha256 literals, {urls} download urls, "
              f"{versions} version literals, {copies} of them its own copy")
    findings.note(f"NOTE {ID} a literal that equals the record is reported, not refused: the "
                  f"drift A11 names is a pin that disagrees with the baseline, and a bump that "
                  f"leaves a copy behind is refused here")
    findings.note(f"NOTE {ID} commit boundaries are not read: the history half of A11 is decided "
                  f"by making a partial bump fail, not by inspecting a diff")
    for line in findings.notes:
        print(line)
    if args.json:
        print(json.dumps({"id": ID, "harness_pin": not findings.items,
                          "findings": [{"code": c, "detail": d} for c, d in findings.items],
                          "notes": findings.notes}, indent=2))
    if findings.items:
        sys.stdout.flush()
        for code, detail in findings.items:
            print(f"FATAL {ID} {code} {detail}", file=sys.stderr)
        named = ", ".join(sorted({c for c, _ in findings.items}))
        print(f"{ID}: the harness pin is not the recorded baseline ({named})", file=sys.stderr)
        return 1
    if not args.json:
        print(f"PASS {ID} every pin literal agrees with {BASELINE} and no consumer reads a pin it "
              f"cannot resolve, at {root}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
