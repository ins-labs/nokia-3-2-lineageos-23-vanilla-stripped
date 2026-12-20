#!/usr/bin/env python3
"""Capture a guarded, single QMP tap on the known Settings About device Back button."""
import datetime as dt
import re
import subprocess
import sys
import time
from pathlib import Path

from PIL import Image, ImageChops

SCRIPTS = Path(__file__).resolve().parent
HEADER = (23, 4, 244, 58)


def main(out, coords):
    if not re.fullmatch(r"[0-9]{1,4},[0-9]{1,4}", coords):
        raise ValueError("qmp_proof_tap must be off or X,Y")
    x, y = map(int, coords.split(","))
    evidence = out / "qmp-evidence"
    evidence.mkdir(exist_ok=True)
    index = evidence / "index.txt"

    def say(line):
        with index.open("a") as stream:
            print(line, file=stream)
        print(line, flush=True)

    def qmp(*args):
        return subprocess.check_output(
            [sys.executable, str(SCRIPTS / "qmp-display.py"), str(out), *map(str, args)],
            text=True, timeout=35,
        ).strip()

    def shot(step):
        stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        stem = f"{step}-{stamp}"
        source = Path(qmp("shot", stem + ".ppm"))
        with Image.open(source) as bmp:
            frame = bmp.convert("RGB")
        name = stem + ".png"
        frame.save(evidence / name)
        return frame, name

    def header_similarity(frame):
        if frame.size != (1280, 800):
            return 0.0
        ref = Image.open(SCRIPTS / "qmp-fixtures/about-device-header.png").convert("L").point(lambda n: 255 if n > 100 else 0)
        actual = frame.crop(HEADER).convert("L").point(lambda n: 255 if n > 100 else 0)
        union = sum(ImageChops.lighter(ref, actual).histogram()[1:])
        overlap = sum(ImageChops.darker(ref, actual).histogram()[1:])
        return overlap / union if union else 0.0

    def differing_pixels(a, b):
        if a.size != b.size:
            return -1
        hist = ImageChops.difference(a, b).convert("L").histogram()
        return sum(hist[16:])

    try:
        before, name = shot("01-before")
        match = header_similarity(before)
        say(f"01 {name}: Settings About device header match={match:.3f}; no input yet")
        if match < 0.88 or not (30 <= x <= 73 and 10 <= y <= 54):
            say("02 no tap: verified Settings Back target not found at the configured coordinate")
            return 1
        w, h = before.size
        qmp("move", x, y, w, h)
        time.sleep(0.8)
        moved, name = shot("02-pointer")
        say(f"02 {name}: moved to ({x},{y}); {differing_pixels(before, moved)} changed pixels at luma delta >=16")
        if header_similarity(moved) < 0.80:
            say("03 no tap: the expected Settings screen changed before the tap")
            return 1
        qmp("tap", x, y, w, h)
        time.sleep(2)
        after, name = shot("03-after-tap")
        diff = differing_pixels(moved, after)
        still_about = header_similarity(after)
        say(f"03 {name}: tapped Settings Back at ({x},{y}); {diff} changed pixels; About device header match={still_about:.3f}")
        # A cursor-only/small animation difference does not count as navigation. The frames
        # still need visual review to name the resulting Android page.
        return 0 if diff >= 5000 and still_about < 0.50 else 1
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        say(f"QMP proof incomplete: {type(exc).__name__}: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]), sys.argv[2]))
