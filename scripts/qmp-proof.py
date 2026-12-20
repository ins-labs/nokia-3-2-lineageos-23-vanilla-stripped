#!/usr/bin/env python3
"""Collect frames around one fixed-coordinate QMP input probe on the disposable guest."""
import datetime as dt
import os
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

    def guest_snapshot(phase):
        token = "QMP_INPUT_" + phase.upper()
        log = out / ("guest-logcat-private/hvc-console.log" if os.environ.get("GUEST_LOGCAT_LOKI") == "on" else "hvc-console.log")
        begin = ("===" + token + "_BEGIN===").encode()
        end = ("===" + token + "_END===").encode()
        offset = log.stat().st_size if log.exists() else 0
        body = b""
        try:
            fd = os.open(out / "console-in.fifo", os.O_WRONLY | os.O_NONBLOCK)
            try:
                os.write(fd, (token + "\n").encode())
            finally:
                os.close(fd)
            deadline = time.monotonic() + 28
            while time.monotonic() < deadline:
                if log.exists():
                    with log.open("rb") as transcript:
                        transcript.seek(offset)
                        recent = transcript.read(512 * 1024)
                    _, marker, candidate = recent.partition(begin)
                    if marker:
                        body, complete, _ = candidate.partition(end)
                        if complete:
                            (evidence / f"guest-input-{phase}.txt").write_bytes(b"\n".join(line for line in body.splitlines() if b"HARNESS-LIVE-LOGCAT" not in line) + b"\n")
                            say(f"Guest input snapshot {phase}: complete")
                            return
                time.sleep(0.25)
            say(f"Guest input snapshot {phase}: timed out waiting for framed hvc1 response")
        except OSError as exc:
            say(f"Guest input snapshot {phase}: {exc}")
        if body:
            (evidence / f"guest-input-{phase}-partial.txt").write_bytes(b"\n".join(line for line in body.splitlines() if b"HARNESS-LIVE-LOGCAT" not in line) + b"\n")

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
        if os.environ.get("QMP_WAIT_FOR_PREUPLOAD") == "1":
            (evidence / "before-ready").touch()
            deadline = time.monotonic() + 180
            while not (evidence / "before-uploaded").exists():
                if (evidence / "before-upload-failed").exists() or time.monotonic() >= deadline:
                    say("02 no input: pre-tap frame upload did not complete")
                    return 1
                time.sleep(1)
            say("01 pre-tap frame upload confirmed before input")
        w, h = before.size
        # Always preserve the visual sequence around the requested coordinate. A header
        # mismatch changes the interpretation, not whether a coordinate probe is sent.
        # The only supported targets are the old Back test and the Legal information row.
        is_legal_row = 130 <= x <= 1150 and 470 <= y <= 514
        is_back = 30 <= x <= 73 and 10 <= y <= 54
        if not ((is_legal_row or is_back) and x < w and y < h):
            say("Coordinate outside the permitted proof region; no input was requested at this location")
            return 1
        transport_ok = True
        try:
            qmp("move", x, y, w, h)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            transport_ok = False
            say(f"02 move command error: {exc}")
        time.sleep(0.8)
        moved, name = shot("02-pointer")
        say(f"02 {name}: pointer probe ({x},{y}); {differing_pixels(before, moved)} changed pixels at luma delta >=16")
        moved_match = header_similarity(moved)
        try:
            say("03 pre-tap input route: " + qmp("route", x, y, w, h))
            guest_snapshot("before")
            say("03 actual tap input route: " + qmp("tap", x, y, w, h))
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            transport_ok = False
            say(f"03 tap command error: {exc}")
        guest_snapshot("after")
        time.sleep(2)
        after, name = shot("03-after-tap")
        diff = differing_pixels(moved, after)
        still_about = header_similarity(after)
        target = ("Legal information row" if is_legal_row else "Settings Back") if moved_match >= 0.80 else "unidentified control at proof coordinate"
        say(f"03 {name}: tap probe ({x},{y}) target={target}; {diff} changed pixels; About device header match={still_about:.3f}")
        # The frame sequence must still be inspected to name the resulting page.
        return 0 if transport_ok and match >= 0.88 and moved_match >= 0.80 and diff >= 5000 and still_about < 0.50 else 1
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        say(f"QMP proof incomplete: {type(exc).__name__}: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]), sys.argv[2]))
