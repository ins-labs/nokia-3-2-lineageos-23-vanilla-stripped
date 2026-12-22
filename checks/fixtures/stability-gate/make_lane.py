#!/usr/bin/env python3
"""Build a lane output directory for CHK-STABILITY-GATE, one scenario at a time.

A lane is a run of the guest under test. This script writes the four artefacts
`checks/check_stability_gate.py` reads, on the guest-uptime clock the plan's own evidence uses,
so the check can be run by hand against a directory that looks like a lane's:

    python3 checks/fixtures/stability-gate/make_lane.py /tmp/lane pass
    checks/check_stability_gate.py /tmp/lane

Scenarios: pass, pid-churn, pid-absent, census-gap, census-short, focus-short, focus-fallback, anr-frame,
no-page, hash-mismatch, no-anchor, frames-empty.

The frames are the four captures this repository already calibrated its frame judge on
(`tests/frame-gate/fixtures/`): a drawn page, a page under a dialog, and a blank frame. They are
copied, not regenerated, so the verdicts here are the real checker's verdicts.

`pass` is a clean lane: one pid from uptime 700 to 1700, Settings focused throughout, a drawn
page frame at 900 s and another at 1300 s, inside the 900 s window that opens at 712 s. Every
other scenario is `pass` with exactly one thing changed, which is what makes each one a planted
violation of exactly one condition.
"""
import hashlib
import pathlib
import shutil
import sys

ROOT = pathlib.Path(__file__).resolve().parents[3]
FIXTURES = ROOT / "tests" / "frame-gate" / "fixtures"
SETTINGS = ("mCurrentFocus=Window{2b1f0a1 u0 "
            "com.android.settings/com.android.settings.Settings$MyDeviceInfoActivity}")
LAUNCHER = "mCurrentFocus=Window{2b1f0a1 u0 com.android.launcher3/.uioverrides.FallbackHome}"
ANCHOR = 712
END = 1700


def census(pid_changes=None):
    lines = []
    for up in range(700, END + 1, 2):
        pid = "5874"
        if pid_changes and up >= pid_changes:
            pid = "8857"
        lines.append(f"{up} {pid}")
    return lines


def focus(always=None, focus_short=False):
    lines = []
    for up in range(700, END + 1, 2):
        text = always or SETTINGS
        if focus_short and up > 760:
            text = LAUNCHER
        lines.append(f"{up} {text}")
    return lines


def frame(index, up, name, wrong_hash=False):
    path = FIXTURES / name
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if wrong_hash:
        digest = "0" * 64
    return f"{up} frames/{name} {digest}"


def build(dest, scenario):
    dest = pathlib.Path(dest)
    if dest.exists():
        shutil.rmtree(dest)
    (dest / "frames").mkdir(parents=True)

    if scenario != "no-anchor":
        (dest / "boot-completed.txt").write_text(f"uptime={ANCHOR}\n")

    pid_changes = 1200 if scenario == "pid-churn" else None
    samples = census(pid_changes)
    if scenario == "pid-absent":
        samples = [f"{up} " for up in range(700, END + 1, 2)]
    if scenario == "census-gap":
        samples = [s for s in samples if not (1000 <= int(s.split()[0]) <= 1100)]
    if scenario == "census-short":
        samples = [s for s in samples if int(s.split()[0]) <= 1400]
    (dest / "ss-samples.txt").write_text("\n".join(samples) + "\n")

    if scenario == "focus-fallback":
        focus_lines = focus(always=LAUNCHER)
    elif scenario == "focus-short":
        focus_lines = focus(focus_short=True)
    else:
        focus_lines = focus()
    (dest / "focus-samples.txt").write_text("\n".join(focus_lines) + "\n")

    frames = []
    if scenario == "no-page":
        frames.append(frame(0, 900, "anr-no-page.png"))
    elif scenario == "anr-frame":
        frames.append(frame(0, 900, "clean-page-f.png"))
        frames.append(frame(0, 1100, "dialog-over-page.png"))
    elif scenario == "hash-mismatch":
        frames.append(frame(0, 900, "clean-page-f.png", wrong_hash=True))
    elif scenario == "frames-empty":
        pass
    else:
        frames.append(frame(0, 900, "clean-page-f.png"))
        frames.append(frame(0, 1300, "clean-page-h.png"))
    for line in frames:
        name = line.split()[1].split("/", 1)[1]
        shutil.copy2(FIXTURES / name, dest / "frames" / name)
    (dest / "frames" / "index.txt").write_text("\n".join(frames) + ("\n" if frames else ""))
    return dest


def main(argv):
    if len(argv) != 2:
        print(__doc__)
        return 2
    dest, scenario = argv
    known = ("pass", "pid-churn", "pid-absent", "census-gap", "census-short", "focus-short", "focus-fallback",
             "anr-frame", "no-page", "hash-mismatch", "no-anchor", "frames-empty")
    if scenario not in known:
        print(f"unknown scenario {scenario!r}; want one of {', '.join(known)}", file=sys.stderr)
        return 2
    print(build(dest, scenario))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
