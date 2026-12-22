#!/usr/bin/env python3
"""CHK-G05-PRESENT: every non-ablation lane carries the G-05 winning config.

Plan row A10 (`moos-labs/gsi-boot-review`, RULES.md at 45a62d4):

  "G-05 winning config present in every non-ablation lane (statsd-only LD_LIBRARY_PATH +
   `ro.vndk.version=34`) | check: `g05-present` pre-dispatch"

The plan names a check and no artefact. The config is decided before dispatch, so this check
reads the files a dispatch resolves to:

  .github/workflows/harness.yml              the dispatch: the two inputs that carry G-05
  scripts/strip.sh                           what is injected into the image, and the default mode
  scripts/run-pass.sh                        where the VNDK pin is written into the vendor image
  scripts/harness-vendor/zz-harness-serial.rc  the vendor rc that carries the LD_LIBRARY_PATH
  scripts/lib.sh                             proves that rc is the one the pass installs

What it decides, and why each decision is A10:

  A10's failure mode is silent: a lane that loses the winning config does not fail, it boots
  differently and its result is compared with lanes that had the config. So the check decides
  that the config a lane gets **without naming anything** is the winning one, and that the
  winning value is the one actually applied:

  - `vndk` defaults to `34` (the recorded winning value), and the pass rewrites
    `ro.vndk.version=` in the fetched vendor image with it. A lane that names `off` is an
    ablation by name, which is allowed; a default that is `off` makes every lane an ablation.
  - `inject_mode` defaults to `copy`, the mode that puts the two statsd libraries in
    `/system/lib64`, and `strip.sh` injects exactly those two and no other library under it.
  - the vendor rc the pass installs exports an `LD_LIBRARY_PATH` of exactly one entry,
    `/apex/com.android.os.statsd/lib64`. G-05 is *statsd-only*: a broader path changes which
    linker namespace the vendor sees, which is the deviation the winning config was chosen over.

Codes:

  G05-VNDK-DEFAULT        the `vndk` input's default is not 34
  G05-VNDK-WIRED          the workflow does not pass the `vndk` input to the pass as VNDK_VERSION
  G05-VNDK-APPLIED        the pass does not rewrite ro.vndk.version from VNDK_VERSION
  G05-INJECT-DEFAULT      the `inject_mode` input or strip.sh does not default to copy
  G05-INJECT-WIRED        the workflow does not pass the `inject_mode` input to the strip
  G05-STATSD-ONLY         strip.sh injects a library other than statsd's two
  G05-LDPATH-MISSING      the vendor rc exports no LD_LIBRARY_PATH
  G05-LDPATH-NOT-STATSD-ONLY  the vendor rc's LD_LIBRARY_PATH is not exactly the statsd APEX dir
  G05-RC-UNUSED           the pass does not install that rc from harness-vendor

What this check cannot decide, stated rather than papered over:

  - Whether the config survived to the guest. `ro.vndk.version` and the linker path are applied
    inside the image the lane flashes; that they took effect is A8's marker and A14's evidence,
    not this check's.
  - Whether an ablation lane is a deliberate experiment. The plan allows ablation lanes; this
    check refuses a default that makes every lane one, and names the value a lane would have to
    name to get there.

Usage:
  checks/check_g05_present.py [--root DIR] [--json]

Exit 0 when the winning config is the default and is wired to the pass, 1 with one
`FATAL CHK-G05-PRESENT <CODE> ...` line per break, 2 when the check cannot run.
"""
import argparse
import json
import re
import sys
from pathlib import Path

ID = "CHK-G05-PRESENT"

WORKFLOW = ".github/workflows/harness.yml"
STRIP = "scripts/strip.sh"
PASS = "scripts/run-pass.sh"
LIB = "scripts/lib.sh"
RC = "scripts/harness-vendor/zz-harness-serial.rc"

WINNING_VNDK = "34"
WINNING_INJECT = "copy"
STATSD_DIR = "/apex/com.android.os.statsd/lib64"
STATSD_LIBS = ("libstatspull.so", "libstatssocket.so")


class Findings:
    def __init__(self):
        self.items = []
        self.notes = []

    def add(self, code, detail):
        self.items.append((code, detail))

    def note(self, line):
        self.notes.append(line)


def input_defaults(text):
    """`workflow_dispatch.inputs.<name>.default`, read textually."""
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


def read(root, rel, findings):
    path = root / rel
    if not path.is_file():
        findings.add("G05-ARGS", f"{rel} is not in the tree: A10's winning config cannot be "
                                 f"decided from files that are not there")
        return None
    return path.read_text(encoding="utf-8", errors="replace")


def check_vndk(workflow, pass_sh, findings):
    defaults = input_defaults(workflow)
    if "vndk" not in defaults:
        findings.add("G05-VNDK-DEFAULT",
                     f"{WORKFLOW} declares no `vndk` input, so a lane gets no VNDK pin and the "
                     f"winning config's ro.vndk.version={WINNING_VNDK} is absent")
    elif defaults["vndk"] != WINNING_VNDK:
        findings.add("G05-VNDK-DEFAULT",
                     f"{WORKFLOW} defaults `vndk` to {defaults['vndk']!r}; A10's winning config is "
                     f"ro.vndk.version={WINNING_VNDK}, so every lane that names nothing would run "
                     f"an ablation instead of the winning config")

    if not re.search(r"VNDK_VERSION:\s*\$\{\{\s*inputs\.vndk\s*\}\}", workflow):
        findings.add("G05-VNDK-WIRED",
                     f"{WORKFLOW} does not pass the `vndk` input to the pass as VNDK_VERSION: the "
                     f"winning value would be declared and never reach the lane")
    if "VNDK_VERSION" not in pass_sh or "ro\\.vndk\\.version=" not in pass_sh:
        findings.add("G05-VNDK-APPLIED",
                     f"{PASS} does not rewrite ro.vndk.version from VNDK_VERSION: the pin is "
                     f"declared and not applied, which is the state G-05 was chosen to leave")


def check_inject(workflow, strip_sh, findings):
    defaults = input_defaults(workflow)
    if defaults.get("inject_mode") != WINNING_INJECT:
        findings.add("G05-INJECT-DEFAULT",
                     f"{WORKFLOW} defaults `inject_mode` to {defaults.get('inject_mode')!r}; the "
                     f"winning config is {WINNING_INJECT!r} (the two statsd libraries in "
                     f"/system/lib64)")
    if not re.search(r"INJECT_MODE:\s*\$\{\{\s*inputs\.inject_mode\s*\}\}", workflow):
        findings.add("G05-INJECT-WIRED",
                     f"{WORKFLOW} does not pass the `inject_mode` input to the strip")
    if not re.search(r'INJECT_MODE="\$\{INJECT_MODE:-' + WINNING_INJECT + r'\}"', strip_sh):
        findings.add("G05-INJECT-DEFAULT",
                     f"{STRIP} does not default INJECT_MODE to {WINNING_INJECT!r}")

    m = re.search(r'^INJECT_LIBS="([^"]*)"', strip_sh, re.MULTILINE)
    if not m:
        findings.add("G05-STATSD-ONLY",
                     f"{STRIP} declares no INJECT_LIBS: the winning config's two statsd libraries "
                     f"cannot be shown to be what is injected")
    else:
        libs = tuple(m.group(1).split())
        if set(libs) != set(STATSD_LIBS):
            findings.add("G05-STATSD-ONLY",
                         f"{STRIP} injects {', '.join(libs) or 'nothing'}; the winning config is "
                         f"statsd-only, exactly {', '.join(STATSD_LIBS)}")


def check_ldpath(rc, lib_sh, findings):
    entries = []
    for line in rc.split("\n"):
        m = re.match(r"^\s*export\s+LD_LIBRARY_PATH\s+(\S+)\s*$", line)
        if m:
            entries.append(m.group(1))
    if not entries:
        findings.add("G05-LDPATH-MISSING",
                     f"{RC} exports no LD_LIBRARY_PATH: the statsd APEX lib dir is then not in the "
                     f"linker's search path, which is half of the winning config")
    else:
        for value in entries:
            parts = [p for p in value.split(":") if p]
            if parts != [STATSD_DIR]:
                findings.add("G05-LDPATH-NOT-STATSD-ONLY",
                             f"{RC} exports LD_LIBRARY_PATH={value}; the winning config is "
                             f"statsd-only, exactly {STATSD_DIR}. A broader path changes the "
                             f"linker namespace the vendor sees, which is the deviation G-05 was "
                             f"chosen over")
    if "harness-vendor" not in lib_sh or "zz-harness-serial.rc" not in lib_sh:
        findings.add("G05-RC-UNUSED",
                     f"{LIB} does not install {RC} into the vendor image: a config in a file the "
                     f"pass never copies is a config no lane runs")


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
        print(f"FATAL {ID} G05-ARGS unknown argument(s): {' '.join(unknown)}", file=sys.stderr)
        return 2

    root = Path(args.root).resolve() if args.root else Path(__file__).resolve().parents[1]
    findings = Findings()
    texts = {rel: read(root, rel, findings) for rel in (WORKFLOW, STRIP, PASS, LIB, RC)}
    if any(text is None for text in texts.values()):
        for code, detail in findings.items:
            print(f"FATAL {ID} {code} {detail}", file=sys.stderr)
        return 2

    check_vndk(texts[WORKFLOW], texts[PASS], findings)
    check_inject(texts[WORKFLOW], texts[STRIP], findings)
    check_ldpath(texts[RC], texts[LIB], findings)

    defaults = input_defaults(texts[WORKFLOW])
    print(f"vndk:        input default {defaults.get('vndk')!r}, winning {WINNING_VNDK!r}")
    print(f"inject:      input default {defaults.get('inject_mode')!r}, winning "
          f"{WINNING_INJECT!r}, libraries {', '.join(STATSD_LIBS)}")
    print(f"ld_library:  {RC} -> {STATSD_DIR} (statsd-only)")
    findings.note(f"NOTE {ID} an ablation lane is allowed: it names a non-default value, and this "
                  f"check refuses only a default that makes every lane one")
    findings.note(f"NOTE {ID} that the config took effect inside the guest is A8's marker and "
                  f"A14's evidence, not this check's")
    for line in findings.notes:
        print(line)
    if args.json:
        print(json.dumps({"id": ID, "g05_present": not findings.items,
                          "findings": [{"code": c, "detail": d} for c, d in findings.items],
                          "notes": findings.notes}, indent=2))
    if findings.items:
        sys.stdout.flush()
        for code, detail in findings.items:
            print(f"FATAL {ID} {code} {detail}", file=sys.stderr)
        named = ", ".join(sorted({c for c, _ in findings.items}))
        print(f"{ID}: the G-05 winning config is not what a lane gets ({named})", file=sys.stderr)
        return 1
    if not args.json:
        print(f"PASS {ID} every non-ablation lane carries statsd-only LD_LIBRARY_PATH and "
              f"ro.vndk.version={WINNING_VNDK}, at {root}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
