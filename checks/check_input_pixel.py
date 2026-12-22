#!/usr/bin/env python3
"""CHK-INPUT-PIXEL: a real input changed the pixels, and nothing in the guest was scripted to do it.

Plan row A15 (`moos-labs/gsi-boot-review`, RULES.md at 45a62d4):

  "Realtime = post-boot-chosen input -> pixel change; scripted taps/root shell insufficient
   | check: `input-pixel`"

The plan names a check and no artefact. The harness already writes one, in `scripts/qmp-proof.py`,
which sends a QMP input to a disposable guest and captures the frame before and after it. This
check reads that record and the frames it names:

  <lane-dir>/qmp-evidence/index.txt    one line per step, as qmp-proof.py writes it
  <lane-dir>/qmp-evidence/*.png        the frames the record names
  <lane-dir>/qmp-evidence/guest-input-{before,after}.txt   the guest console snapshot around it

The record's own lines, which this check parses:

  01 <png>: Settings About device header match=<m>; no input yet
  02 <png>: pointer probe (<x>,<y>); <n> changed pixels at luma delta >=16
  03 pre-tap input route: <route>
  03 actual tap input route: <route>
  03 <png>: tap probe (<x>,<y>) target=<name>; <n> changed pixels; About device header match=<m>

What it decides, and where each number comes from:

  - a frame was captured **before any input**, and that frame is the page under test: the About
    device header match is at least 0.88, the threshold `qmp-proof.py` itself uses to accept the
    pre-tap frame. A black frame or a launcher frame is not a starting point for "input changed
    the pixels".
  - the input was delivered **by the input device**: the record carries the tap route line. A tap
    the guest performed itself has no route, and is refused.
  - the frame after the input differs by **at least 5000 pixels** at the record's own luma
    threshold, and the page it shows is **no longer the About device header** (match below 0.50).
    A repaint of the same page is not a change of page.
  - the frames the record names **exist and are frames of the size the probe used**: the PNG's
    own IHDR is read, and the tap coordinate must lie inside it.
  - **no guest-side input** appears in the console snapshots taken around the tap: `input tap`,
    `input keyevent`, `sendevent`, `screencap`. A15 says a scripted tap is insufficient, so a
    guest that tapped itself is refused even if the pixels changed.

Codes:

  IP-EVIDENCE-MISSING   the lane holds no qmp-evidence/index.txt
  IP-PRE-FRAME          no frame was captured before the input
  IP-PAGE-NOT-DRAWN     the pre-input frame is not the page under test (header match < 0.88)
  IP-INPUT-ERROR        the record names a transport error, an aborted proof, or a coordinate it
                        refused to send
  IP-NOT-QMP            no tap was delivered through the input device
  IP-ORDER              the input line precedes the pre-input frame, so no frame shows the page
                        the input was chosen on
  IP-POST-FRAME         no frame was captured after the input
  IP-NO-CHANGE          the frame after the input changed fewer than 5000 pixels
  IP-SAME-PAGE          the frame after the input still shows the About device header
  IP-FRAME-MISSING      a frame the record names is absent, is not a PNG, or does not hold the
                        coordinate the probe used
  IP-GUEST-SIDE-INPUT   a console snapshot shows the guest tapping, keying or sending events
                        itself, so the change cannot be attributed to the input device

What this check cannot decide, stated rather than papered over:

  - Who chose the coordinate. A15 says "post-boot-chosen"; the record can show that the frame was
    captured and described before the input, and that the input landed inside it, but not that a
    person looked at it first. The coordinate set the harness accepts is bounded by its own proof
    region, and that bound is in `qmp-proof.py`, not here.
  - That the pixels moved because of the input rather than a timer. The console snapshots and the
    single input in the record are what this check has; a guest animation between the two frames
    would also change pixels. The 0.50 header bound and the 5000-pixel floor are what
    `qmp-proof.py` uses to tell a page change from a repaint, and they are not proof either.
  - That the guest under test is the image the lane claims. That is A8's marker and A14's
    evidence.

Usage:
  checks/check_input_pixel.py <lane-dir> [--json]

Exit 0 when the record shows a delivered input, a page before it and a different page after it,
1 with one `FATAL CHK-INPUT-PIXEL <CODE> ...` line per break, 2 when the check cannot run (no lane
directory, no record).
"""
import argparse
import json
import re
import struct
import sys
from pathlib import Path

ID = "CHK-INPUT-PIXEL"

PRE_HEADER_MIN = 0.88     # qmp-proof.py's own pre-tap acceptance threshold
AFTER_HEADER_MAX = 0.50   # and its "the page changed" threshold
MIN_CHANGED = 5000        # and its minimum changed pixels at luma delta >= 16

PRE = re.compile(r"^01 (?P<png>\S+\.png): .*header match=(?P<match>[0-9.]+)")
POINTER = re.compile(r"^02 (?P<png>\S+\.png): pointer probe \((?P<x>\d+),(?P<y>\d+)\); "
                     r"(?P<changed>-?\d+) changed pixels")
PRE_ROUTE = re.compile(r"^03 pre-tap input route: ")
TAP_ROUTE = re.compile(r"^03 actual tap input route: ")
AFTER = re.compile(r"^03 (?P<png>\S+\.png): tap probe \((?P<x>\d+),(?P<y>\d+)\) "
                   r"target=(?P<target>.*?); (?P<changed>-?\d+) changed pixels; "
                   r"About device header match=(?P<match>[0-9.]+)")
ERROR = re.compile(r"(command error|QMP proof incomplete|outside the permitted proof region|"
                   r"no input was requested|did not complete)")
GUEST_INPUT = re.compile(r"\b(input tap|input keyevent|input swipe|sendevent|screencap)\b")


class Findings:
    def __init__(self):
        self.items = []
        self.notes = []

    def add(self, code, detail):
        self.items.append((code, detail))

    def note(self, line):
        self.notes.append(line)


def png_size(path):
    """The width and height from a PNG's IHDR, or None when the file is not a PNG."""
    try:
        head = path.read_bytes()[:24]
    except OSError:
        return None
    if len(head) < 24 or head[:8] != b"\x89PNG\r\n\x1a\n" or head[12:16] != b"IHDR":
        return None
    width, height = struct.unpack(">II", head[16:24])
    return width, height


def main(argv):
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("lane_dir", nargs="?")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("-h", "--help", action="store_true")
    args, unknown = ap.parse_known_args(argv)
    if args.help:
        print(__doc__)
        return 0
    if unknown:
        print(f"FATAL {ID} IP-ARGS unknown argument(s): {' '.join(unknown)}", file=sys.stderr)
        return 2
    if not args.lane_dir:
        print(f"FATAL {ID} IP-ARGS no lane directory given", file=sys.stderr)
        return 2
    lane = Path(args.lane_dir).resolve()
    if not lane.is_dir():
        print(f"FATAL {ID} IP-ARGS {lane} is not a directory", file=sys.stderr)
        return 2
    evidence = lane / "qmp-evidence"
    index = evidence / "index.txt"
    if not index.is_file():
        print(f"FATAL {ID} IP-EVIDENCE-MISSING {index} is missing: A15 cannot be decided without "
              f"the frame sequence around an input", file=sys.stderr)
        return 2

    findings = Findings()
    lines = index.read_text(encoding="utf-8", errors="replace").split("\n")

    pre = tap = after = None
    pointer = None
    pre_line = tap_line = after_line = -1
    for n, line in enumerate(lines, 1):
        text = line.strip()
        if not text:
            continue
        if ERROR.search(text):
            findings.add("IP-INPUT-ERROR",
                         f"index.txt:{n} records an input that did not happen: {text[:160]}")
        m = PRE.match(text)
        if m:
            pre, pre_line = m.groupdict(), n
            continue
        m = POINTER.match(text)
        if m:
            pointer = m.groupdict()
            continue
        if TAP_ROUTE.match(text):
            tap, tap_line = {"route": text.split(": ", 1)[1]}, n
            continue
        m = AFTER.match(text)
        if m:
            after, after_line = m.groupdict(), n

    if pre is None:
        findings.add("IP-PRE-FRAME",
                     "index.txt records no frame before the input: A15's change has to be measured "
                     "against a page that existed before anything was sent")
    elif float(pre["match"]) < PRE_HEADER_MIN:
        findings.add("IP-PAGE-NOT-DRAWN",
                     f"the frame before the input is not the page under test: About device header "
                     f"match={pre['match']}, and this check reads A15's starting point as at least "
                     f"{PRE_HEADER_MIN}. A black frame, a launcher or a boot screen is not a page "
                     f"an input can be shown to have changed")

    if tap is None:
        findings.add("IP-NOT-QMP",
                     "index.txt records no delivered tap: without the input route line there is no "
                     "evidence an input was sent through the input device, which is what A15 asks "
                     "for and what a guest-side script cannot provide")
    elif pre is not None and tap_line < pre_line:
        findings.add("IP-ORDER",
                     f"index.txt sends the tap at line {tap_line} and captures the pre-input frame "
                     f"at line {pre_line}: the input precedes the frame that is supposed to show "
                     f"what it was chosen on")

    if after is None:
        findings.add("IP-POST-FRAME",
                     "index.txt records no frame after the tap: a change that was never captured "
                     "is not a change")
    elif tap is not None and after_line < tap_line:
        findings.add("IP-POST-FRAME",
                     f"index.txt captures the post-tap frame at line {after_line} and sends the tap "
                     f"at line {tap_line}: the frame precedes the input it is supposed to show")
    else:
        changed = int(after["changed"])
        if changed < MIN_CHANGED:
            findings.add("IP-NO-CHANGE",
                         f"the frame after the tap changed {changed} pixels at the record's own luma "
                         f"threshold, and this check reads A15's pixel change as at least "
                         f"{MIN_CHANGED}: an input that moved nothing did not change the page")
        if float(after["match"]) >= AFTER_HEADER_MAX:
            findings.add("IP-SAME-PAGE",
                         f"the frame after the tap still matches the About device header at "
                         f"{after['match']} (this check refuses at or above {AFTER_HEADER_MAX}): "
                         f"the pixels moved and the page did not")

    for label, entry in (("pre-input", pre), ("post-tap", after)):
        if not entry:
            continue
        size = png_size(evidence / entry["png"])
        if size is None:
            findings.add("IP-FRAME-MISSING",
                         f"the {label} frame {entry['png']} is missing or is not a PNG: the record "
                         f"names a frame the lane did not keep, and a named frame is the evidence")
            continue
        if "x" not in entry:
            continue
        width, height = size
        x, y = int(entry["x"]), int(entry["y"])
        if not (0 <= x < width and 0 <= y < height):
            findings.add("IP-FRAME-MISSING",
                         f"the {label} probe coordinate ({x},{y}) is outside the {width}x{height} "
                         f"frame {entry['png']}: an input at a coordinate the frame does not hold "
                         f"cannot have landed on the page that frame shows")

    if pointer is not None and tap is not None:
        findings.note(f"NOTE {ID} pointer probe before the tap moved {pointer['changed']} pixels at "
                      f"({pointer['x']},{pointer['y']}); the tap itself is the input A15 asks about")

    for name in ("guest-input-before.txt", "guest-input-after.txt"):
        path = evidence / name
        if not path.is_file():
            continue
        body = path.read_text(encoding="utf-8", errors="replace")
        hit = GUEST_INPUT.search(body)
        if hit:
            findings.add("IP-GUEST-SIDE-INPUT",
                         f"{name} shows the guest running `{hit.group(0)}`: A15 says a scripted tap "
                         f"or a root shell is insufficient, so a change the guest made itself is "
                         f"not the input->pixel evidence the row asks for")

    print(f"record:   {index}: {len(lines)} lines")
    if pre:
        print(f"before:   {pre['png']} header match={pre['match']} (>= {PRE_HEADER_MIN} is the page)")
    if tap:
        print(f"input:    {tap['route'][:100]}")
    if after:
        print(f"after:    {after['png']} target={after['target'][:40]} changed={after['changed']} "
              f"header match={after['match']}")
    findings.note(f"NOTE {ID} the record and the frames are the lane's own: this check decides that "
                  f"an input was delivered into a page and that the page changed, not that a person "
                  f"chose the coordinate")
    for line in findings.notes:
        print(line)
    if args.json:
        print(json.dumps({"id": ID, "input_pixel": not findings.items,
                          "findings": [{"code": c, "detail": d} for c, d in findings.items],
                          "notes": findings.notes}, indent=2))
    if findings.items:
        sys.stdout.flush()
        for code, detail in findings.items:
            print(f"FATAL {ID} {code} {detail}", file=sys.stderr)
        named = ", ".join(sorted({c for c, _ in findings.items}))
        print(f"{ID}: no delivered input changed the page ({named})", file=sys.stderr)
        return 1
    if not args.json:
        print(f"PASS {ID} a delivered input changed the page: {after['changed']} pixels, header "
              f"match {after['match']} after, at {lane}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
