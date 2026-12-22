#!/usr/bin/env python3
"""CHK-PHASE-DOOM: A9's three phase budgets, decided from one lane's own phase record.

Plan row A9: "Phase doom: boot 900 s, settle +1800 s, cap 2700 s" (`moos-labs/gsi-boot-review`,
RULES.md at 45a62d4).

The plan names three numbers and no artefact. This check therefore defines one, and says so here
so a lane can write it before the check is ever run against it. It is the only artefact this check
reads:

  phases.txt, in the lane directory, one line per phase boundary, appended as the boundary is
  crossed, on the guest uptime clock the plan's own evidence uses (F-01):

      # written by the lane harness, one line per boundary, appended
      0.0     vm-start
      612.4   boot-completed
      2412.4  settle-end
      2412.4  pass-end

  Format: `<guest uptime in seconds> <phase>`, whitespace separated, `#` lines and blank lines
  ignored. The four phase names are `vm-start`, `boot-completed`, `settle-end` and `pass-end`;
  any other name is refused rather than skipped, and a name that appears twice is refused too.

  Writer: the lane harness (`scripts/run-pass.sh`, `harness/scripts/run-pass.sh` in the lane's
  checkout), appending one line per boundary as it is crossed. The clock is the guest's own: the
  console's `[seconds]` prefix, scoped to the image stage by `image-serial-offset.txt`, which is
  the source the harness already records beside the host clock; `/proc/uptime` is the same clock,
  and this check reads a number rather than a source, so either writer is read the same way. The
  host clock is not used for these numbers: they are guest phase durations, and subtracting a host
  clock from a guest clock is the mistake B9 names. B9's rule is about latency (B8) and is not
  weakened here: this check measures no latency and prints no latency.

What the three numbers are read as, and where that reading is mine rather than the plan's:

  boot    `vm-start` -> `boot-completed`, must be <= 900 s        (A9's "boot 900 s")
  settle  `boot-completed` -> `settle-end`, must be >= the settle budget in force
  cap     `vm-start` -> `settle-end`, must be <= 2700 s           (A9's "cap 2700 s")

  "settle +1800 s" is read as 1800 s *after* boot_completed, which is the only reading that makes
  the third number mean anything: 900 + 1800 = 2700 exactly, so a lane that spends its whole boot
  budget has no settle budget left. The check prints that arithmetic on every run, and when a lane
  is over the cap it names the phase that ate it.

  The plan gives no tolerance, so this check has none: `--boot-s`, `--settle-s` and `--cap-s` exist
  to state a different budget explicitly, and the numbers in force are printed on every run.

The settle tier, and where it comes from:

  Moos ruled on 2026-12-22: "Keep mechanism, TCG budget back to 1800." The tier below is what that
  leaves: a lane declares itself, the declaration is in the run's own artifact, and the budget is
  the plan's. The earlier ruling ("Settle 300 guest seconds on TCG, explicit fraction") rested on a
  0.04x throughput figure that turned out to be two broken instruments, and the lane went on to
  complete the full 1800 s settle at about 0.9x. The
  plan row pinned in checks/rules.lock does not carry that tier - its text still says
  "settle +1800 s" - so this check enforces the ruling, and the row needs to name the tier at the
  next plan revision. That edit is the plan's, not this repository's; until it lands, a reader of
  the row alone would not know a TCG lane may settle 300 s, and the check's own output is the
  record that it did.

  The declaration is the lane's own artifact, `settle-tier.txt` in the lane directory, written by
  the pass when the lane is dispatched with a tier:

      tier=tcg
      settle_s=300
      fraction=300/1800

  The rules it decides:

  - No `settle-tier.txt`: no tier, and the settle budget is 1800 s. A lane that says nothing is
    held to the plan's number, so nothing is softened by silence.
  - `tier=tcg`: the settle budget is the plan's 1800 s. Moos ruled on 2026-12-22 to keep this
    mechanism but put the TCG budget back to 1800 s, after the lane showed the full settle completes
    in near real time and the earlier 0.04x figure was an artefact of two bad instruments. The tier
    is therefore a declaration, not a licence to settle less: a TCG lane that declares 300 s is
    refused, because nothing entitles it to a shorter settle any more
    to whoever reads the result.
  - `tier=tcg` with a `settle_s` other than 1800 is refused: 1800 is the tier's budget, and a lane
    that declares the tier and then sets its own number is taking a budget nobody ruled.
  - A tier name this check does not know is refused, never treated as "no tier": a typo would
    otherwise buy the smaller settle silently.
  - If the lane's own `runner-facts.txt` (the file CHK-RUNNER-LABEL reads) says `qemu_accel` is
    anything but `tcg`, a TCG tier declaration is refused. The tier is named for the accelerator,
    and a KVM lane claiming it is exactly the lane that would take 300 s without being entitled
    to it. An absent facts file is not evidence of either, and is not refused here.
  - The boot and cap bounds are not tiered. Only the settle is.

  Every settle finding names the tier it judged and the number it used, so a reader never has to
  infer whether 300 or 1800 was in force.

Codes this check can print (the phase codes are unchanged; the tier adds these):

  SETTLE-TIER-EMPTY        settle-tier.txt exists and records nothing
  SETTLE-TIER-UNPARSEABLE  a line is not `key=value`
  SETTLE-TIER-KEY          a key is missing (tier, settle_s, fraction), or is one this check does
                           not read
  SETTLE-TIER-DUPLICATE    a key is recorded twice
  SETTLE-TIER-UNKNOWN      the tier name is not one this check knows (today: tcg)
  SETTLE-TIER-BUDGET       the declared settle_s is not the tier's budget
  SETTLE-FRACTION-MISSING  a tier that shortens the settle does not state its fraction
  SETTLE-FRACTION-WRONG    the fraction does not equal settle_s/1800
  SETTLE-TIER-NOT-TCG      the tier is tcg and the lane's runner facts say another accelerator

What this check cannot decide, stated rather than papered over:

  - Firmware time. Guest uptime starts at kernel start, so a boot measured from `vm-start` on the
    guest clock excludes the firmware and pre-kernel seconds. That makes the boot number smaller
    than the wall-clock boot, and this check will not borrow a host clock to close the gap (B9).
    A lane that wants the wall-clock boot must record it as its own evidence, under its own row.
  - That the boundaries were recorded when they happened. A lane can write any uptime it likes;
    what this check proves is that the record the lane published is internally consistent and
    inside A9's budgets, not that the harness was honest when it wrote it.
  - Anything about what the guest did between the boundaries. A9 budgets time; A14, B1-B7 and the
    stability gate decide what happened in it.

Usage:
  checks/check_phase_doom.py <lane-dir> [--boot-s 900] [--settle-s 1800] [--cap-s 2700] [--json]

Exit 0 when all three budgets hold and every boundary is present, 1 with one
`FATAL CHK-PHASE-DOOM <CODE> ...` line per failed condition, 2 when the check cannot run (no lane
directory, bad flags) or when the record is missing or unreadable.
"""
import argparse
import json
import sys
from pathlib import Path

ID = "CHK-PHASE-DOOM"
PHASES = ("vm-start", "boot-completed", "settle-end", "pass-end")
REQUIRED = ("vm-start", "boot-completed", "settle-end", "pass-end")
BOOT_S = 900.0
SETTLE_S = 1800.0          # the budget when the lane declares no tier
CAP_S = 2700.0
# The tiers this check knows, and the settle budget each one carries. A tier that shortens the
# settle must also state the fraction of the full budget it is taking.
TIER_BUDGETS = {"tcg": 1800.0}
TIER_KEYS = ("tier", "settle_s", "fraction")


class Findings:
    def __init__(self):
        self.items = []
        self.notes = []

    def add(self, code, detail):
        self.items.append((code, detail))

    def note(self, line):
        self.notes.append(line)


def number(text):
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def load_phases(lane_dir, findings):
    """The four boundaries, or None when the record cannot place them.

    Every refusal here is about the record, not about the lane's behaviour: a missing boundary is
    never filled in from the phase before it, because the whole question A9 asks is when the phase
    ended.
    """
    path = lane_dir / "phases.txt"
    if not path.is_file():
        findings.add("PHASE-EVIDENCE-MISSING",
                     f"{path.name} is missing from the lane output: A9's three budgets cannot be "
                     f"decided without the boundaries they are measured between")
        return None
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").split("\n")
    except OSError as exc:
        findings.add("PHASE-EVIDENCE-MISSING", f"{path.name} is unreadable: {exc}")
        return None

    marks = {}
    ok = True
    seen_any = False
    for n, line in enumerate(lines, 1):
        text = line.strip()
        if not text or text.startswith("#"):
            continue
        seen_any = True
        parts = text.split()
        if len(parts) != 2:
            findings.add("PHASE-UNPARSEABLE",
                         f"phases.txt:{n} is not `<uptime> <phase>`: {text[:70]!r}")
            ok = False
            continue
        up = number(parts[0])
        name = parts[1]
        if up is None or up < 0:
            findings.add("PHASE-UNPARSEABLE",
                         f"phases.txt:{n} has no guest uptime in seconds: {parts[0]!r}")
            ok = False
            continue
        if name not in PHASES:
            findings.add("PHASE-UNKNOWN",
                         f"phases.txt:{n} names phase {name!r}; the four this check reads are "
                         f"{', '.join(PHASES)}, and an unknown phase is refused rather than "
                         f"skipped")
            ok = False
            continue
        if name in marks:
            findings.add("PHASE-DUPLICATE",
                         f"phases.txt:{n} records {name} again (first at uptime "
                         f"{marks[name]:.1f} s, now at {up:.1f} s); two boundaries with one name "
                         f"is a record that cannot say which is the phase's end")
            ok = False
            continue
        marks[name] = up
    if not seen_any:
        findings.add("PHASE-EVIDENCE-EMPTY",
                     "phases.txt holds no boundary line; an empty record is not a phase that ran")
        return None
    if not ok:
        return None

    missing = [p for p in REQUIRED if p not in marks]
    if missing:
        # A9's own failure mode: the evidence does not say when a phase ended. Named separately
        # from a generic absence, because a lane that recorded a phase start and not its end is
        # claiming a phase it cannot show the length of.
        ended = [p for p in missing if p in ("settle-end", "pass-end")]
        for phase in missing:
            if phase in ended and ("boot-completed" in marks):
                findings.add("PHASE-END-UNKNOWN",
                             f"phases.txt records no {phase}: the phase's end is unknown, and a "
                             f"phase that never ended cannot be shown to have had its budget")
            else:
                findings.add("PHASE-MISSING",
                             f"phases.txt records no {phase}; the budgets A9 measures between "
                             f"these boundaries cannot be placed")
        return None
    return marks


def load_settle_tier(lane_dir, findings, out):
    """The declared tier, or (None, the plan's settle budget) when the lane declares none.

    Silence is the full budget. Every other outcome is either a named tier with its budget or a
    refusal: a tier this check cannot read is never quietly read as "no tier", because that is the
    shape that would let a lane take 300 s by misspelling the declaration.
    """
    path = lane_dir / "settle-tier.txt"
    if not path.is_file():
        return None, None, None
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").split("\n")
    except OSError as exc:
        findings.add("SETTLE-TIER-UNPARSEABLE", f"{path.name} is unreadable: {exc}")
        return None, None, None

    values = {}
    seen_any = False
    for n, line in enumerate(lines, 1):
        text = line.strip()
        if not text or text.startswith("#"):
            continue
        seen_any = True
        if "=" not in text:
            findings.add("SETTLE-TIER-UNPARSEABLE",
                         f"{path.name}:{n} is not `<key>=<value>`: {text[:70]!r}; the three keys "
                         f"are {', '.join(TIER_KEYS)}")
            return None, None, None
        key, value = (part.strip() for part in text.split("=", 1))
        if key not in TIER_KEYS:
            findings.add("SETTLE-TIER-KEY",
                         f"{path.name}:{n} names key {key!r}; this check reads only "
                         f"{', '.join(TIER_KEYS)}, and a key nothing reads cannot be part of the "
                         f"declaration")
            return None, None, None
        if key in values:
            findings.add("SETTLE-TIER-DUPLICATE",
                         f"{path.name}:{n} records {key} again; two values for one declaration is "
                         f"a record that cannot say which budget the lane took")
            return None, None, None
        values[key] = value
    if not seen_any:
        findings.add("SETTLE-TIER-EMPTY",
                     f"{path.name} records no key; an empty file is not a lane that declared no "
                     f"tier - it is a lane whose declaration says nothing")
        return None, None, None

    tier = values.get("tier", "")
    if not tier:
        findings.add("SETTLE-TIER-KEY",
                     f"{path.name} records no `tier`; a file that declares a budget without "
                     f"naming the tier cannot be judged")
        return None, None, None
    if tier not in TIER_BUDGETS:
        findings.add("SETTLE-TIER-UNKNOWN",
                     f"{path.name} declares tier={tier!r}; the tiers this check knows are "
                     f"{', '.join(sorted(TIER_BUDGETS))}. An unknown name is refused rather than "
                     f"read as no tier, because a typo would otherwise buy the smaller settle")
        return None, None, None

    budget = TIER_BUDGETS[tier]
    declared = number(values.get("settle_s", ""))
    if "settle_s" not in values or declared is None:
        findings.add("SETTLE-TIER-KEY",
                     f"{path.name} declares tier={tier} and no numeric `settle_s`; the tier's "
                     f"budget is {budget:g}s and the record has to state the number it used")
        return None, None, None
    if abs(declared - budget) > 1e-9:
        findings.add("SETTLE-TIER-BUDGET",
                     f"{path.name} declares tier={tier} with settle_s={declared:g}, and that "
                     f"tier's budget is {budget:g}s. A lane that names the tier and then sets its "
                     f"own number is taking a budget nobody ruled")
        return None, None, None

    fraction_text = values.get("fraction", "")
    # A stated fraction is checked even when the budget is the full one: a lane that writes
    # fraction=300/1800 next to settle_s=1800 is claiming a shortfall it is not taking, and a
    # reader would believe the fraction over the number.
    if fraction_text or budget < SETTLE_S:
        if not fraction_text:
            findings.add("SETTLE-FRACTION-MISSING",
                         f"{path.name} declares tier={tier}, which settles {budget:g}s of the "
                         f"plan's {SETTLE_S:g}s, and states no `fraction`; the shortfall has to "
                         f"be declared, not left for a reader to work out")
            return None, None, None
        try:
            num, den = (float(part) for part in fraction_text.split("/", 1))
        except (TypeError, ValueError):
            findings.add("SETTLE-FRACTION-WRONG",
                         f"{path.name} records fraction={fraction_text!r}, which is not `<n>/<d>`")
            return None, None, None
        if den <= 0 or abs(num / den - budget / SETTLE_S) > 1e-9:
            findings.add("SETTLE-FRACTION-WRONG",
                         f"{path.name} records fraction={fraction_text}, and the share of the "
                         f"plan's settle this tier takes is {budget:g}/{SETTLE_S:g} "
                         f"({budget / SETTLE_S:.4f})")
            return None, None, None

    if tier == "tcg":
        facts = lane_dir / "runner-facts.txt"
        if facts.is_file():
            accel = None
            for line in facts.read_text(encoding="utf-8", errors="replace").split("\n"):
                if line.strip().startswith("qemu_accel="):
                    accel = line.split("=", 1)[1].strip()
                    break
            if accel is not None and accel != "tcg":
                findings.add("SETTLE-TIER-NOT-TCG",
                             f"{path.name} declares tier=tcg and runner-facts.txt says "
                             f"qemu_accel={accel}: the tier is named for the accelerator, and this "
                             f"lane is not running on it")
                return None, None, None
    return tier, budget, fraction_text or None


def check_boot(marks, budget, findings, out):
    span = marks["boot-completed"] - marks["vm-start"]
    out.append(f"boot:   vm-start {marks['vm-start']:.1f} -> boot-completed "
               f"{marks['boot-completed']:.1f} = {span:.1f}s, budget {budget:g}s")
    if span < 0:
        findings.add("PHASE-ORDER",
                     f"boot-completed at uptime {marks['boot-completed']:.1f} s precedes vm-start "
                     f"at {marks['vm-start']:.1f} s; the record's order is not the phase order")
    elif span > budget:
        findings.add("PHASE-BOOT-OVER",
                     f"boot took {span:.1f}s of guest uptime from vm-start to boot-completed, and "
                     f"A9's budget is {budget:g}s")
    return span


def check_settle(marks, budget, findings, out, tier_note="no tier declared"):
    span = marks["settle-end"] - marks["boot-completed"]
    out.append(f"settle: boot-completed {marks['boot-completed']:.1f} -> settle-end "
               f"{marks['settle-end']:.1f} = {span:.1f}s, budget {budget:g}s")
    if span < 0:
        findings.add("PHASE-ORDER",
                     f"settle-end at uptime {marks['settle-end']:.1f} s precedes boot-completed "
                     f"at {marks['boot-completed']:.1f} s; the settle phase is inside the boot")
    elif span < budget:
        findings.add("PHASE-SETTLE-SHORT",
                     f"settle ran {span:.1f}s from boot-completed to settle-end, and the budget in "
                     f"force is {budget:g}s ({tier_note}); a settle cut short cannot show the "
                     f"system held still")
    return span


def check_cap(marks, cap, boot_span, settle_span, findings, out, settle_budget=None):
    """A9's cap is the boot+settle envelope, not the whole pass.

    Moos ruled on 2026-12-22 (Slack 1797921198.172369): "A9 cap is boot+settle envelope, test
    stage outside." So the cap is measured from vm-start to settle-end. pass-end is still
    recorded and still checked for order, but a test stage that runs after the settle is outside
    the envelope by the plan's own reading, and counting it here would fail every lane that
    settles and then tests.
    """
    end = marks["settle-end"]
    span = end - marks["vm-start"]
    out.append(f"cap:    vm-start {marks['vm-start']:.1f} -> settle-end {end:.1f} = "
               f"{span:.1f}s, cap {cap:g}s (boot+settle envelope; pass-end "
               f"{marks['pass-end']:.1f} is outside it)")
    if span < 0:
        findings.add("PHASE-ORDER",
                     f"settle-end at uptime {end:.1f} s precedes vm-start at "
                     f"{marks['vm-start']:.1f} s")
    elif span > cap:
        over = span - cap
        cause = ""
        if boot_span is not None and boot_span > BOOT_S:
            fixed = SETTLE_S if settle_budget is None else settle_budget
            cause = (f"; the boot alone was {boot_span - BOOT_S:.1f}s over its own budget, and "
                     f"with settle fixed at {fixed:g}s that overrun lands on the cap")
        findings.add("PHASE-CAP-OVER",
                     f"boot+settle ran {span:.1f}s of guest uptime from vm-start to settle-end, "
                     f"{over:.1f}s over A9's {cap:g}s envelope{cause}")
    return span


def check_order(marks, findings, out):
    """A guest reboot resets /proc/uptime; a record that goes backwards is two boots."""
    sequence = sorted(marks.items(), key=lambda kv: PHASES.index(kv[0]))
    for (name_a, up_a), (name_b, up_b) in zip(sequence, sequence[1:]):
        if up_b < up_a:
            findings.add("PHASE-CLOCK-RESET",
                         f"phases.txt goes backwards between {name_a} ({up_a:.1f} s) and "
                         f"{name_b} ({up_b:.1f} s): guest uptime resets at a reboot, so these "
                         f"boundaries are not on one clock and their differences mean nothing")
    out.append("order: " + " -> ".join(f"{name}@{up:.1f}" for name, up in sequence))


def check_anchor(lane_dir, marks, findings, out):
    """If A14's anchor is in the lane, the two records must agree about boot_completed."""
    path = lane_dir / "boot-completed.txt"
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8", errors="replace").split("\n"):
        text = line.strip()
        if not text:
            continue
        value = number(text.split("=", 1)[1].strip() if "=" in text else text)
        if value is None:
            findings.add("PHASE-ANCHOR-CONFLICT",
                         f"boot-completed.txt line {text[:60]!r} is not an uptime in seconds, so "
                         f"it cannot be compared with phases.txt")
            return
        if abs(value - marks["boot-completed"]) > 0.5:
            findings.add("PHASE-ANCHOR-CONFLICT",
                         f"phases.txt puts boot-completed at uptime "
                         f"{marks['boot-completed']:.1f} s and boot-completed.txt says "
                         f"{value:.1f} s; two records of one boundary disagree")
        else:
            out.append(f"anchor: boot-completed.txt agrees with phases.txt at {value:.1f}s")
        return


def main(argv):
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("lane_dir", nargs="?")
    ap.add_argument("--boot-s", type=float, default=BOOT_S)
    ap.add_argument("--settle-s", type=float, default=SETTLE_S)
    ap.add_argument("--cap-s", type=float, default=CAP_S)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("-h", "--help", action="store_true")
    args, unknown = ap.parse_known_args(argv)
    if args.help:
        print(__doc__)
        return 0
    if unknown:
        print(f"FATAL {ID} PHASE-ARGS unknown argument(s): {' '.join(unknown)}", file=sys.stderr)
        return 2
    if not args.lane_dir:
        print(f"FATAL {ID} PHASE-ARGS no lane directory given", file=sys.stderr)
        return 2
    lane_dir = Path(args.lane_dir).resolve()
    if not lane_dir.is_dir():
        print(f"FATAL {ID} PHASE-ARGS {lane_dir} is not a directory", file=sys.stderr)
        return 2
    for name, value in (("boot", args.boot_s), ("settle", args.settle_s), ("cap", args.cap_s)):
        if value <= 0:
            print(f"FATAL {ID} PHASE-ARGS --{name}-s must be positive, got {value:g}",
                  file=sys.stderr)
            return 2

    findings = Findings()
    out = [f"budgets: boot {args.boot_s:g}s, settle {args.settle_s:g}s (the plan's), cap "
           f"{args.cap_s:g}s (A9; boot + settle = {args.boot_s + args.settle_s:g}s against a "
           f"{args.cap_s:g}s cap)"]
    tier, tier_budget, fraction = load_settle_tier(lane_dir, findings, out)
    settle_budget = tier_budget if tier else args.settle_s
    if tier and fraction:
        tier_note = f"tier {tier}, {fraction} of the plan's settle"
        out.append(f"tier:   {tier}, settle budget {tier_budget:g}s of the plan's {SETTLE_S:g}s "
                   f"(fraction {fraction})")
    elif tier:
        tier_note = f"tier {tier}"
        out.append(f"tier:   {tier}, settle budget {tier_budget:g}s")
    else:
        tier_note = "no tier declared"
        out.append(f"tier:   none declared, so settle is held to {settle_budget:g}s")
    out.append(f"settle: budget in force {settle_budget:g}s ({tier_note})")
    if tier and args.settle_s != SETTLE_S:
        findings.note(f"NOTE {ID} --settle-s {args.settle_s:g} was stated and the lane declares "
                      f"tier {tier}: the tier's budget {tier_budget:g}s is the one in force")
    marks = load_phases(lane_dir, findings)
    if marks is not None:
        boot_span = check_boot(marks, args.boot_s, findings, out)
        settle_span = check_settle(marks, settle_budget, findings, out, tier_note)
        check_cap(marks, args.cap_s, boot_span, settle_span, findings, out, settle_budget)
        check_order(marks, findings, out)
        check_anchor(lane_dir, marks, findings, out)
        findings.note(f"NOTE {ID} the boot number excludes firmware and pre-kernel time: guest "
                      f"uptime starts at kernel start, and no host clock is borrowed to close "
                      f"that gap (B9)")
    for line in out:
        print(line)
    for line in findings.notes:
        print(line)
    if args.json:
        print(json.dumps({"id": ID, "phase_doom": not findings.items, "settle_tier": tier,
                          "settle_budget_s": settle_budget, "settle_fraction": fraction,
                          "findings": [{"code": c, "detail": d} for c, d in findings.items],
                          "notes": findings.notes, "phases": marks}, indent=2))
    if findings.items:
        sys.stdout.flush()
        for code, detail in findings.items:
            print(f"FATAL {ID} {code} {detail}", file=sys.stderr)
        named = ", ".join(sorted({c for c, _ in findings.items}))
        print(f"{ID}: not within A9's phase budgets ({named})", file=sys.stderr)
        return 1
    if not args.json:
        print(f"PASS {ID} boot {marks['boot-completed'] - marks['vm-start']:.1f}s, settle "
              f"{marks['settle-end'] - marks['boot-completed']:.1f}s against {settle_budget:g}s "
              f"({tier_note}), pass {marks['pass-end'] - marks['vm-start']:.1f}s at {lane_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
