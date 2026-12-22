#!/usr/bin/env python3
"""CHK-RUNNER-LABEL: A12's "x86 forbidden, arm64 only, TCG no KVM", decided from one lane's facts.

Plan row A12: "x86 forbidden, arm64 only, TCG no KVM" (`moos-labs/gsi-boot-review`, RULES.md at
45a62d4). Three claims, and the plan names no artefact for any of them, so this check defines two
and says so here so a lane can write them before the check is ever run against it.

  runner-facts.txt, in the lane directory, written by the lane's first step on the runner, before
  QEMU starts. `<key>=<value>` per line, `#` and blank lines ignored:

      uname_m=aarch64            # `uname -m` on the runner
      runner_label=ubuntu-24.04  # the label the job ran on, as the job saw it
      qemu_accel=tcg             # the accel the lane's QEMU command line passed

  guest-facts.txt, in the lane directory, written by the in-guest evidence script after boot:

      abi=arm64-v8a              # `getprop ro.product.cpu.abi` in the guest
      accel=tcg                  # tcg, or kvm when the guest kernel reports kvm-clock

Which fact decides which claim:

  x86 forbidden   `uname_m` (runner) and `abi` (guest). Both are refused by name: an x86 runner is
                  RUNNER-X86 and an x86 guest is GUEST-NOT-ARM64, because the two are different
                  mistakes and a lane that fixes one should not have to guess which it hit.
  arm64 only      the same two fields, for every other architecture as well: riscv64, ppc64le and
                  anything else are refused, not only x86.
  TCG no KVM      `qemu_accel` on the host and `accel` in the guest. Both are refused on their own
                  (RUNNER-KVM, GUEST-KVM) and they are cross-checked (ACCEL-CONFLICT), because two
                  declarations about one lane that disagree mean at least one of them is wrong.

  Absence is a refusal, never a pass: a lane that records no runner facts, no guest facts, or a
  file without the key that decides a claim, is refused with that key named. A missing fact cannot
  be inferred from the label, from the workflow file, or from the other file.

What this check cannot prove, stated rather than papered over:

  - `runner_label` is not evidence. A label is a string the job was told; `ubuntu-24.04` says
    nothing about the architecture, and a lane that runs on an arm64 host can still be told it is
    on an x86 label. The label is printed and never decides anything.
  - `qemu_accel` is a declaration about a command line. It is what the lane says it passed, not
    what the process did.
  - A guest can be wrong about its own accel. `accel` is read from the guest kernel's own report
    (a `kvm-clock` line), and a KVM guest that boots on another clock source does not print one.
    A guest reporting `tcg` on KVM hardware is a lie this check cannot catch; a guest reporting
    `kvm` where the plan forbids it is caught, which is the direction that matters.
  - That the runner was the machine the job ran on. Both files are written by the lane's own
    scripts, so this check proves the record is internally consistent and says what A12 requires.
    It does not prove the record is true, and no check that reads a lane's own evidence can.

  One reading is a decision, and it is marked here rather than buried: A12 says "x86 forbidden,
  arm64 only", and this check reads "x86" as applying to the runner as well as the guest, so an
  x86_64 runner is refused even when the guest is arm64 under TCG. The other reading - x86 applies
  to the guest only, and an x86 host emulating arm64 is the point of TCG - is available as
  `--allow-x86-host`, which admits such a lane with a printed note instead of silently. The
  default is the reading that refuses more.

Usage:
  checks/check_runner_label.py <lane-dir> [--allow-x86-host] [--json]

Exit 0 when every claim holds, 1 with one `FATAL CHK-RUNNER-LABEL <CODE> ...` line per failed
claim, 2 when the check cannot run (no lane directory, bad flags).
"""
import argparse
import json
import sys
from pathlib import Path

ID = "CHK-RUNNER-LABEL"
ARM64 = ("aarch64", "aarch64_be", "arm64", "arm64-v8a")
X86 = ("x86_64", "x86-64", "amd64", "i386", "i486", "i586", "i686", "x86")
ACCELS = ("tcg", "kvm")
RUNNER_KEYS = ("uname_m", "runner_label", "qemu_accel")
GUEST_KEYS = ("abi", "accel")


class Findings:
    def __init__(self):
        self.items = []
        self.notes = []

    def add(self, code, detail):
        self.items.append((code, detail))

    def note(self, line):
        self.notes.append(line)


def load_facts(lane_dir, name, keys, missing_code, findings):
    """`<key>=<value>` lines, or None when the file cannot decide the claims it is for."""
    path = lane_dir / name
    if not path.is_file():
        findings.add(missing_code,
                     f"{name} is missing from the lane output: the claims it carries cannot be "
                     f"decided from anything else, and absence is not a pass")
        return None
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").split("\n")
    except OSError as exc:
        findings.add(missing_code, f"{name} is unreadable: {exc}")
        return None
    facts, ok = {}, True
    for n, line in enumerate(lines, 1):
        text = line.strip()
        if not text or text.startswith("#"):
            continue
        if "=" not in text:
            findings.add(f"{name.split('.')[0].upper()}-UNPARSEABLE",
                         f"{name}:{n} is not `<key>=<value>`: {text[:70]!r}")
            ok = False
            continue
        key, _, value = text.partition("=")
        key, value = key.strip(), value.strip()
        if not key or not value:
            findings.add(f"{name.split('.')[0].upper()}-UNPARSEABLE",
                         f"{name}:{n} has an empty key or value: {text[:70]!r}")
            ok = False
            continue
        if key in facts and facts[key] != value:
            findings.add(f"{name.split('.')[0].upper()}-UNPARSEABLE",
                         f"{name}:{n} sets {key} to {value!r} after {facts[key]!r}; two values "
                         f"for one fact is a record that cannot say what the lane ran on")
            ok = False
            continue
        facts[key] = value
    if not ok:
        return None
    absent = [k for k in keys if k not in facts]
    for key in absent:
        findings.add("FACT-MISSING",
                     f"{name} records no {key}; every claim this check decides reads that key, "
                     f"and a key that is absent is not a fact that holds")
    if absent:
        return None
    return facts


def check_runner(facts, allow_x86, findings, out):
    arch = facts["uname_m"].lower()
    out.append(f"runner: uname_m={arch} runner_label={facts['runner_label']!r} "
               f"qemu_accel={facts['qemu_accel'].lower()} (label is not evidence)")
    if arch in X86:
        if allow_x86:
            findings.note(f"NOTE {ID} the runner reports {arch} and --allow-x86-host is set: "
                          f"A12 is being read as a guest-architecture rule, and this run's "
                          f"record says the guest is arm64 under TCG")
        else:
            findings.add("RUNNER-X86",
                         f"the runner reports uname_m={arch}; A12 forbids x86, and this check "
                         f"reads that as covering the runner. If the plan means the guest only, "
                         f"--allow-x86-host admits this lane and prints why")
    elif arch not in ARM64:
        findings.add("RUNNER-NOT-ARM64",
                     f"the runner reports uname_m={arch}; A12 allows arm64 only, and this is "
                     f"neither arm64 nor x86")
    accel = facts["qemu_accel"].lower()
    if accel not in ACCELS:
        findings.add("RUNNER-ACCEL-UNKNOWN",
                     f"runner-facts.txt says qemu_accel={facts['qemu_accel']!r}; the only accels "
                     f"this check can place are {', '.join(ACCELS)}")
    elif accel == "kvm":
        findings.add("RUNNER-KVM",
                     f"the lane's QEMU command line passed qemu_accel=kvm; A12 says TCG, no KVM")
    return accel


def check_guest(facts, findings, out):
    abi = facts["abi"].lower()
    out.append(f"guest:  abi={abi} accel={facts['accel'].lower()}")
    if abi in X86:
        findings.add("GUEST-NOT-ARM64",
                     f"the guest reports ro.product.cpu.abi={abi}; A12 forbids an x86 guest")
    elif abi not in ARM64:
        findings.add("GUEST-NOT-ARM64",
                     f"the guest reports ro.product.cpu.abi={abi}; A12 allows arm64 only")
    accel = facts["accel"].lower()
    if accel not in ACCELS:
        findings.add("GUEST-ACCEL-UNKNOWN",
                     f"guest-facts.txt says accel={facts['accel']!r}; the guest must say tcg or "
                     f"kvm, and a guest that cannot say is not a guest that ran under TCG")
    elif accel == "kvm":
        findings.add("GUEST-KVM",
                     f"the guest reports accel=kvm (its kernel printed a kvm-clock source); A12 "
                     f"says TCG, no KVM")
    return accel


def main(argv):
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("lane_dir", nargs="?")
    ap.add_argument("--allow-x86-host", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("-h", "--help", action="store_true")
    args, unknown = ap.parse_known_args(argv)
    if args.help:
        print(__doc__)
        return 0
    if unknown:
        print(f"FATAL {ID} RUNNER-ARGS unknown argument(s): {' '.join(unknown)}", file=sys.stderr)
        return 2
    if not args.lane_dir:
        print(f"FATAL {ID} RUNNER-ARGS no lane directory given", file=sys.stderr)
        return 2
    lane_dir = Path(args.lane_dir).resolve()
    if not lane_dir.is_dir():
        print(f"FATAL {ID} RUNNER-ARGS {lane_dir} is not a directory", file=sys.stderr)
        return 2

    findings = Findings()
    out = ["A12: x86 forbidden, arm64 only, TCG no KVM "
           f"(runner reading: {'guest only' if args.allow_x86_host else 'runner and guest'})"]
    runner = load_facts(lane_dir, "runner-facts.txt", RUNNER_KEYS, "RUNNER-FACTS-MISSING",
                        findings)
    guest = load_facts(lane_dir, "guest-facts.txt", GUEST_KEYS, "GUEST-FACTS-MISSING", findings)
    runner_accel = check_runner(runner, args.allow_x86_host, findings, out) if runner else None
    guest_accel = check_guest(guest, findings, out) if guest else None
    if runner_accel and guest_accel and runner_accel in ACCELS and guest_accel in ACCELS:
        if runner_accel != guest_accel:
            findings.add("ACCEL-CONFLICT",
                         f"the lane says qemu_accel={runner_accel} on the runner and the guest "
                         f"reports accel={guest_accel}; two declarations about one lane that "
                         f"disagree mean at least one of them is wrong")
        else:
            out.append(f"accel:  runner and guest agree on {runner_accel}")
    findings.note(f"NOTE {ID} both files are written by the lane's own scripts: this check "
                  f"proves the record is consistent and says what A12 requires, not that the "
                  f"record is true")
    for line in out:
        print(line)
    for line in findings.notes:
        print(line)
    if args.json:
        print(json.dumps({"id": ID, "a12": not findings.items,
                          "findings": [{"code": c, "detail": d} for c, d in findings.items],
                          "notes": findings.notes}, indent=2))
    if findings.items:
        sys.stdout.flush()
        for code, detail in findings.items:
            print(f"FATAL {ID} {code} {detail}", file=sys.stderr)
        named = ", ".join(sorted({c for c, _ in findings.items}))
        print(f"{ID}: not A12's runner and guest ({named})", file=sys.stderr)
        return 1
    if not args.json:
        print(f"PASS {ID} runner {runner['uname_m']} (label {runner['runner_label']!r}), guest "
              f"{guest['abi']}, {runner_accel}, no KVM, at {lane_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
