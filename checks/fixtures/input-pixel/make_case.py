#!/usr/bin/env python3
"""Materialise one case for CHK-INPUT-PIXEL's proof: an evidence directory and its frames.

The frames are three committed PNGs (a drawn About device page, a drawn Legal information page,
and a black frame); a case copies the ones it needs under the names its record uses and writes the
record around them. The pixel counts are the record's own, which is what the check reads: the
fixtures exercise the decisions, not the checker's arithmetic.

  usage: checks/fixtures/input-pixel/make_case.py <dir> <case>

Cases: pass-control, no-pre-frame, page-not-drawn, no-input, input-before-frame, no-post-frame,
no-change, same-page, guest-side-input, frame-missing, transport-error, missing-record.
"""
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FRAMES = HERE / "frames"

BEFORE = "01-before-20261222T064912000000Z.png"
POINTER = "02-pointer-20261222T064913000000Z.png"
AFTER = "03-after-tap-20261222T064916000000Z.png"

PRE_LINE = f"01 {BEFORE}: Settings About device header match={{match}}; no input yet"
POINTER_LINE = (f"02 {POINTER}: pointer probe (600,480); 12 changed pixels at luma delta >=16")
PRE_ROUTE = "03 pre-tap input route: usb-tablet 600 480 1280 800"
TAP_ROUTE = "03 actual tap input route: usb-tablet tap 600 480 1280 800"
AFTER_LINE = (f"03 {AFTER}: tap probe (600,480) target=Legal information row; {{changed}} changed "
              f"pixels; About device header match={{match}}")


def build(case, root):
    match = "0.931"
    changed = "61234"
    after_match = "0.212"
    lines = [PRE_LINE.format(match=match), POINTER_LINE, PRE_ROUTE, TAP_ROUTE,
             AFTER_LINE.format(changed=changed, match=after_match)]
    frames = {BEFORE: "about-device.png", POINTER: "about-device.png", AFTER: "legal-info.png"}
    guest = None
    record = True

    if case == "pass-control":
        pass
    elif case == "no-pre-frame":
        lines = [line for line in lines if not line.startswith("01 ")]
    elif case == "page-not-drawn":
        lines[0] = PRE_LINE.format(match="0.412")
        frames[BEFORE] = "black.png"
    elif case == "no-input":
        lines = [line for line in lines if "tap input route" not in line]
    elif case == "input-before-frame":
        lines = [TAP_ROUTE, PRE_LINE.format(match=match), POINTER_LINE, PRE_ROUTE,
                 AFTER_LINE.format(changed=changed, match=after_match)]
    elif case == "no-post-frame":
        lines = [line for line in lines if not line.startswith("03 " + AFTER)]
    elif case == "no-change":
        lines[-1] = AFTER_LINE.format(changed="120", match=after_match)
    elif case == "same-page":
        lines[-1] = AFTER_LINE.format(changed=changed, match="0.930")
        frames[AFTER] = "about-device.png"
    elif case == "guest-side-input":
        guest = "HARNESS-WIN: input tap 600 480\n"
    elif case == "frame-missing":
        frames.pop(BEFORE)
    elif case == "transport-error":
        lines.insert(2, "02 move command error: closed")
    elif case == "missing-record":
        record = False
    else:
        raise SystemExit(f"unknown case {case!r}")

    root = Path(root)
    evidence = root / "qmp-evidence"
    evidence.mkdir(parents=True, exist_ok=True)
    for name, source in frames.items():
        shutil.copyfile(FRAMES / source, evidence / name)
    if record:
        (evidence / "index.txt").write_text("\n".join(lines) + "\n")
    if guest:
        (evidence / "guest-input-after.txt").write_text(guest)
    return root


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    print(build(sys.argv[2], sys.argv[1]))
