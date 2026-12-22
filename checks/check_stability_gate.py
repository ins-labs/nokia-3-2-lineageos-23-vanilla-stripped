#!/usr/bin/env python3
"""CHK-STABILITY-GATE: the plan's stability definition, decided from one lane's artefacts.

Plan row A14: "Stability = no pid churn 15 min + Settings focused 60 s + Settings pixels + no
ANR frame" (`moos-labs/gsi-boot-review`, RULES.md at 45a62d4). The plan's own expansion is
08-consolidated-plan.md section 5, "Stability gate (all must hold, one artifact set)":

  - No framework pid change for 15 min after `boot_completed` (2 s pid census, real dumps
    archived).
  - Settings focused (not ANR dialog / NotificationShade / FallbackHome) 60 continuous seconds.
  - Screencap pixels show Settings surface (frame opened and judged; `check-frame.py` verdict
    line on that exact frame hash).
  - No ANR dialog in any frame of the window.

Those four are the four conditions below. The plan's pid-census evidence is named in the
extraction (F-01): `pidof system_server` every 2 s, the sampler writing `"$up $pids"` to
`ss-samples.txt`, i.e. one `<guest uptime> <pid>` line per sample.

Usage:
  checks/check_stability_gate.py <lane-dir> [--window-s 900] [--focus-s 60]
                                 [--max-gap-s 2] [--focus-max-gap-s 2] [--json]

  The lane directory holds, all on the guest uptime clock the plan's own evidence uses:
    boot-completed.txt   `uptime=<seconds>`: guest uptime when sys.boot_completed became 1
    ss-samples.txt       `<uptime> <pid>` per sample, the plan's F-01 census
    focus-samples.txt    `<uptime> <focus string>`: the raw mCurrentFocus/topResumedActivity
    frames/index.txt     `<uptime> <file> [<sha256>]`, one line per judged-candidate frame
    frames/<file>        the PNG, judged here by scripts/check-frame.py

Exit 0 when all four conditions hold, 1 with one `FATAL CHK-STABILITY-GATE <CODE> ...` line per
failed condition, 2 when the check cannot run (no lane directory, no frame judge, bad flags).

Every number this check uses comes from the plan, and is printed on every run: the 900 s window
and the 60 s streak are A14's own; the 2 s gap allowance is A14's own census cadence, applied to
the pid samples and (see below) to the focus samples.

What the plan does not give, and what this check therefore does not invent:

  - A sampling cadence for focus. The plan names 2 s only for the pid census, and gives no
    cadence for focus. A 60 s "continuous" streak sampled every 30 s is three points, not
    continuity, so this check requires the streak's samples to be no further apart than the
    census cadence and prints the allowance it used. `--focus-max-gap-s` raises it explicitly.
  - A tolerance on the census cadence. A gap in the census is unobserved time, so this check
    treats a gap above the named cadence as an unobserved interval (`PID-CENSUS-GAP`), names the
    two samples, and leaves any widening to `--max-gap-s` rather than picking a tolerance here.
  - Any frame capture cadence or count. "No ANR dialog in any frame of the window" is decided
    over the frames the lane recorded; a lane that records no frame in the window cannot pass,
    and one that records few frames proves little. The count is printed.
  - The names of three artefacts. The plan names `ss-samples.txt` and the `check-frame.py`
    verdict, and names no file for the boot_completed anchor, the focus samples or the frame
    index. The names above are this check's contract, stated here so a lane can write them.
  - Surface identity. `scripts/check-frame.py` judges shape, not identity: its own docstring
    says a centred card is flagged whether or not it is an ANR. So the pixels condition decides
    "a drawn page with no centred card", and the surface's identity is decided by the focus
    samples (`com.android.settings`), never by this check's pixels.
  - Logcat `am_anr` counts. A14 names an ANR frame, not an ANR count; the count is F-05's metric
    for the matrix, not this gate's condition, and is not read here.
"""
import argparse
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

ID = "CHK-STABILITY-GATE"
ROOT = Path(__file__).resolve().parent.parent
DEFAULT_JUDGE = ROOT / "scripts" / "check-frame.py"

# Section 5's bad-surface list, verbatim. A sample matching one of these is not "Settings
# focused" even if the package name also appears somewhere in the same line.
BAD_SURFACES = ("Application Not Responding", "NotificationShade", "FallbackHome",
                "UsbDebuggingActivity")
SETTINGS = "com.android.settings"


class Findings:
    def __init__(self):
        self.items = []
        self.notes = []

    def add(self, code, detail):
        self.items.append((code, detail))

    def note(self, line):
        self.notes.append(line)


def read_lines(path, what, findings, code):
    if not path.is_file():
        findings.add(code, f"{what} {path.name} is missing from the lane output")
        return None
    try:
        return path.read_text(encoding="utf-8", errors="replace").split("\n")
    except OSError as exc:
        findings.add(code, f"{what} {path.name} is unreadable: {exc}")
        return None


def number(text):
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def load_anchor(lane_dir, findings):
    lines = read_lines(lane_dir / "boot-completed.txt", "boot_completed anchor", findings,
                       "ANCHOR-MISSING")
    if lines is None:
        return None
    for line in lines:
        line = line.strip()
        if not line:
            continue
        value = number(line.split("=", 1)[1].strip() if "=" in line else line)
        if value is None:
            findings.add("ANCHOR-MISSING",
                         f"boot-completed.txt line {line[:60]!r} is not an uptime in seconds; "
                         f"the window cannot be placed")
            return None
        return value
    findings.add("ANCHOR-MISSING", "boot-completed.txt is empty; the window cannot be placed")
    return None


def load_pid_samples(lane_dir, findings):
    lines = read_lines(lane_dir / "ss-samples.txt", "pid census", findings, "CENSUS-MISSING")
    if lines is None:
        return None
    samples = []
    for n, line in enumerate(lines, 1):
        if not line.strip():
            continue
        parts = line.split()
        up = number(parts[0])
        if up is None or len(parts) > 2:
            findings.add("CENSUS-UNPARSEABLE",
                         f"ss-samples.txt:{n} is not `<uptime> <pid>`: {line.strip()[:60]!r}")
            return None
        samples.append((up, parts[1] if len(parts) == 2 else ""))
    samples.sort(key=lambda s: s[0])
    return samples


def load_focus_samples(lane_dir, findings):
    lines = read_lines(lane_dir / "focus-samples.txt", "focus samples", findings,
                       "FOCUS-EVIDENCE-MISSING")
    if lines is None:
        return None
    samples = []
    for n, line in enumerate(lines, 1):
        if not line.strip():
            continue
        parts = line.split(None, 1)
        up = number(parts[0])
        if up is None or len(parts) < 2:
            findings.add("FOCUS-UNPARSEABLE",
                         f"focus-samples.txt:{n} is not `<uptime> <focus>`: {line.strip()[:60]!r}")
            return None
        samples.append((up, parts[1].strip()))
    samples.sort(key=lambda s: s[0])
    return samples


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_frames(lane_dir, findings):
    lines = read_lines(lane_dir / "frames" / "index.txt", "frame index", findings,
                       "FRAMES-MISSING")
    if lines is None:
        return None
    frames = []
    for n, line in enumerate(lines, 1):
        if not line.strip():
            continue
        parts = line.split()
        up = number(parts[0])
        if up is None or len(parts) < 2 or len(parts) > 3:
            findings.add("FRAMES-UNPARSEABLE",
                         f"frames/index.txt:{n} is not `<uptime> <file> [sha256]>`: "
                         f"{line.strip()[:70]!r}")
            return None
        frames.append((up, parts[1], parts[2].lower() if len(parts) == 3 else None, n))
    frames.sort(key=lambda f: f[0])
    return frames


def load_judge(path, findings):
    if not path.is_file():
        findings.add("JUDGE-MISSING", f"frame judge {path} is not a file; pixels cannot be "
                                      f"judged")
        return None
    try:
        spec = importlib.util.spec_from_file_location("check_frame", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    except Exception as exc:  # noqa: BLE001 - any failure here means the judge cannot run
        findings.add("JUDGE-MISSING", f"frame judge {path} would not load: {exc}")
        return None
    if not hasattr(mod, "verdict"):
        findings.add("JUDGE-MISSING", f"frame judge {path} has no verdict() function")
        return None
    return mod


def in_window(up, anchor, window):
    return anchor <= up <= anchor + window


def check_pid(samples, anchor, window, max_gap, findings, out):
    """Condition 1: no framework pid change for the window after boot_completed."""
    inside = [s for s in samples if in_window(s[0], anchor, window)]
    if not inside:
        findings.add("CENSUS-COVERS-NOTHING",
                     f"none of {len(samples)} pid samples falls in the window "
                     f"[{anchor:.0f}, {anchor + window:.0f}] s uptime")
        return
    if inside[0][0] > anchor or inside[-1][0] < anchor + window:
        findings.add("CENSUS-SHORT",
                     f"the census covers {inside[0][0]:.0f}..{inside[-1][0]:.0f} s uptime and "
                     f"the window is {anchor:.0f}..{anchor + window:.0f}: the pid was not "
                     f"observed for all {window:.0f} s")
    gaps = [(b[0] - a[0], a[0], b[0]) for a, b in zip(inside, inside[1:])]
    worst = max(gaps, default=(0.0, 0.0, 0.0))
    out.append(f"pid: {len(inside)} samples in window, first={inside[0][1] or 'absent'} "
               f"max_gap={worst[0]:.1f}s allowance={max_gap:g}s")
    for gap, a, b in gaps:
        if gap > max_gap:
            findings.add("PID-CENSUS-GAP",
                         f"no pid sample between uptime {a:.0f} and {b:.0f} s ({gap:.1f}s); the "
                         f"plan's census is every {max_gap:g}s, so this interval is unobserved")
    if not any(pid for _up, pid in inside):
        findings.add("PID-NEVER-PRESENT",
                     f"`pidof system_server` answered nothing at all {len(inside)} times across the "
                     f"window {anchor:.0f}..{anchor + window:.0f} s: a framework that never ran "
                     f"cannot be shown to have held one pid")
    transitions = [(a[0], a[1], b[0], b[1]) for a, b in zip(inside, inside[1:]) if a[1] != b[1]]
    for before_up, before, up, pid in transitions:
        findings.add("PID-CHURN",
                     f"system_server pid changed between uptime {before_up:.0f} s and "
                     f"{up:.0f} s: {before or 'absent'} -> {pid or 'absent'} "
                     f"(window starts {anchor:.0f} s)")
    if transitions:
        findings.note(f"NOTE {ID} {len(transitions)} pid transition(s) in the window: "
                      f"{', '.join(sorted({f'{a}->{b}' for _, a, _, b in transitions}))}")


def focus_ok(sample):
    text = sample[1]
    if any(bad in text for bad in BAD_SURFACES):
        return False
    return SETTINGS in text.lower()


def check_focus(samples, anchor, window, focus_s, max_gap, findings, out):
    """Condition 2: Settings focused, not a bad surface, for the streak duration."""
    inside = [s for s in samples if in_window(s[0], anchor, window)]
    if not inside:
        findings.add("FOCUS-EVIDENCE-COVERS-NOTHING",
                     f"none of {len(samples)} focus samples falls in the window "
                     f"[{anchor:.0f}, {anchor + window:.0f}] s uptime")
        return
    good = [s for s in inside if focus_ok(s)]
    surfaces = {}
    for _up, text in inside:
        key = next((b for b in BAD_SURFACES if b in text), None) or ("settings" if focus_ok((0, text))
                                                                    else "other")
        surfaces[key] = surfaces.get(key, 0) + 1
    out.append(f"focus: {len(inside)} samples in window, {len(good)} Settings-focused, "
               f"surfaces={surfaces}, streak_required={focus_s:g}s "
               f"sample_allowance={max_gap:g}s")
    if not good:
        findings.add("FOCUS-NEVER-SETTINGS",
                     f"no sample in the window is {SETTINGS} focused; surfaces seen: "
                     f"{', '.join(f'{k}x{v}' for k, v in sorted(surfaces.items()))}")
        return
    best = (0.0, None)
    run = [good[0]]
    runs = []
    for prev, cur in zip(good, good[1:]):
        if cur[0] - prev[0] <= max_gap:
            run.append(cur)
        else:
            runs.append(run)
            run = [cur]
    runs.append(run)
    for run in runs:
        span = run[-1][0] - run[0][0]
        if span > best[0]:
            best = (span, run)
    span, run = best
    if span < focus_s:
        where = (f"longest continuous Settings focus is {span:.0f}s at uptime "
                 f"{run[0][0]:.0f}..{run[-1][0]:.0f} ({len(run)} samples), want {focus_s:g}s")
        findings.add("FOCUS-STREAK-SHORT", where)
        return
    out.append(f"focus: streak {span:.0f}s at uptime {run[0][0]:.0f}..{run[-1][0]:.0f} "
               f"surface={run[0][1][:80]}")


def check_frames(frames, lane_dir, anchor, window, judge, findings, out):
    """Conditions 3 and 4: a judged Settings-surface page, and no ANR dialog in any frame."""
    if not frames:
        findings.add("FRAMES-EMPTY", "frames/index.txt lists no frame; the pixels condition and "
                                     "the ANR-frame condition have nothing to judge")
        return
    inside = [f for f in frames if in_window(f[0], anchor, window)]
    out.append(f"frames: {len(inside)} of {len(frames)} indexed frames in window")
    if not inside:
        findings.add("FRAMES-COVERS-NOTHING",
                     f"none of {len(frames)} indexed frames falls in the window "
                     f"[{anchor:.0f}, {anchor + window:.0f}] s uptime")
        return
    judged = {"pass": 0, "dialog": 0, "no-page": 0, "bad-file": 0}
    for up, rel, want_hash, line_no in inside:
        path = (lane_dir / rel) if not Path(rel).is_absolute() else Path(rel)
        if not path.is_file():
            findings.add("FRAME-MISSING", f"frames/index.txt:{line_no} names {rel}, which is not "
                                          f"in the lane output")
            continue
        got_hash = sha256_of(path)
        if want_hash and want_hash != got_hash:
            findings.add("FRAME-HASH-MISMATCH",
                         f"frames/index.txt:{line_no} records {want_hash} for {rel} and the file "
                         f"hashes to {got_hash}; the verdict would not be on that frame's bytes")
        code, reason, lines = judge.verdict(path)
        label = {0: "pass", 1: "dialog", 2: "no-page", 3: "bad-file"}.get(code, f"exit{code}")
        judged[label] = judged.get(label, 0) + 1
        out.append(f"frame: uptime={up:.0f} file={rel} sha256={got_hash} "
                   f"verdict={label} reason={reason}")
        if code == 1:
            findings.add("ANR-FRAME",
                         f"{rel} at uptime {up:.0f} s shows a card on a drawn page "
                         f"(sha256 {got_hash}): {reason}")
        elif code == 3:
            findings.add("FRAME-UNREADABLE",
                         f"{rel} at uptime {up:.0f} s could not be judged: {reason}")
        elif code == 2:
            findings.note(f"NOTE {ID} {rel} at uptime {up:.0f} s is not a drawn page "
                          f"({reason}); it is not an ANR dialog, and it is not the pixels pass")
    if judged.get("pass", 0) == 0:
        findings.add("PIXELS-NO-SETTINGS-PAGE",
                     f"no frame in the window is a drawn page with no centred card "
                     f"({judged} over {len(inside)} frames): the pixels condition has no "
                     f"passing frame")


def main(argv):
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("lane_dir", nargs="?")
    ap.add_argument("--window-s", type=float, default=900.0)
    ap.add_argument("--focus-s", type=float, default=60.0)
    ap.add_argument("--max-gap-s", type=float, default=2.0)
    ap.add_argument("--focus-max-gap-s", type=float, default=None)
    ap.add_argument("--judge", default=str(DEFAULT_JUDGE))
    ap.add_argument("--json", action="store_true")
    ap.add_argument("-h", "--help", action="store_true")
    args, unknown = ap.parse_known_args(argv)
    if args.help:
        print(__doc__)
        return 0
    if unknown:
        print(f"FATAL {ID} STABILITY-ARGS unknown argument(s): {' '.join(unknown)}",
              file=sys.stderr)
        return 2
    if not args.lane_dir:
        print(f"FATAL {ID} STABILITY-ARGS no lane directory given", file=sys.stderr)
        return 2
    lane_dir = Path(args.lane_dir).resolve()
    if not lane_dir.is_dir():
        print(f"FATAL {ID} STABILITY-ARGS {lane_dir} is not a directory", file=sys.stderr)
        return 2
    focus_gap = args.max_gap_s if args.focus_max_gap_s is None else args.focus_max_gap_s

    findings = Findings()
    judge = load_judge(Path(args.judge), findings)
    if judge is None:
        sys.stdout.flush()
        report(findings, args.json)
        return 2

    out = [f"window: {args.window_s:g}s after boot_completed, focus streak {args.focus_s:g}s, "
           f"census allowance {args.max_gap_s:g}s, focus allowance {focus_gap:g}s "
           f"(all from A14 and plan section 5)"]
    anchor = load_anchor(lane_dir, findings)
    if anchor is not None:
        out.append(f"anchor: boot_completed at uptime {anchor:.0f}s, window "
                   f"{anchor:.0f}..{anchor + args.window_s:.0f}s")
        samples = load_pid_samples(lane_dir, findings)
        if samples:
            check_pid(samples, anchor, args.window_s, args.max_gap_s, findings, out)
        focus = load_focus_samples(lane_dir, findings)
        if focus:
            check_focus(focus, anchor, args.window_s, args.focus_s, focus_gap, findings, out)
        frames = load_frames(lane_dir, findings)
        if frames is not None:
            check_frames(frames, lane_dir, anchor, args.window_s, judge, findings, out)
    else:
        findings.note(f"NOTE {ID} without the boot_completed anchor the pid, focus and frame "
                      f"conditions are not evaluated: the window they are measured in is "
                      f"undefined")

    if not args.json:
        for line in out + findings.notes:
            print(line)
        sys.stdout.flush()
    if findings.items:
        report(findings, args.json)
        return 1
    if args.json:
        print(json.dumps({"id": ID, "stable": True, "lane_dir": str(lane_dir),
                          "window_s": args.window_s, "focus_s": args.focus_s,
                          "report": out, "notes": findings.notes}, indent=2))
        return 0
    print(f"PASS {ID} all four conditions hold in the window at {lane_dir}")
    return 0


def report(findings, as_json):
    if as_json:
        print(json.dumps({"id": ID,
                          "stable": False,
                          "findings": [{"code": c, "detail": d} for c, d in findings.items],
                          "notes": findings.notes}, indent=2))
        return
    for code, detail in findings.items:
        print(f"FATAL {ID} {code} {detail}", file=sys.stderr)
    named = ", ".join(sorted({c for c, _ in findings.items}))
    print(f"{ID}: not stable ({named})", file=sys.stderr)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
