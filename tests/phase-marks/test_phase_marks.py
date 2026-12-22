#!/usr/bin/env python3
"""A9's phase writer writes the guest's own clock, appends, and leaves out what it cannot read.

run-pass.sh appends `phases.txt` boundaries for checks/check_phase_doom.py. The writer is four
lines of shell in a 950-line script that only runs on a runner with a VM, so it is the kind of code
that is never wrong in a way anyone notices: a wrong clock source or a truncating redirect looks
exactly like a working one until a check reads it.

This extracts phase_mark() out of scripts/run-pass.sh and runs it against a fake lane output:

  - the clock is scoped to the image stage by image-serial-offset.txt: a base-VM line with a huge
    [seconds] prefix before the offset is not the number that gets recorded;
  - a boundary is appended, never rewritten: two calls leave two lines in order;
  - a stage with no readable guest clock writes no line and says so, instead of writing a number
    nobody measured (which is what a host clock would be);
  - and the real check reads what the writer wrote: the header line is a comment to it, three
    boundaries are three boundaries, and a record with settle-end as well passes.

usage: tests/phase-marks/test_phase_marks.py
exit:  0 when every case behaved, 1 when one did not
"""
import pathlib
import re
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
PASS = ROOT / "scripts" / "run-pass.sh"
CHECK = ROOT / "checks" / "check_phase_doom.py"

fails = 0
total = 0


def check(ok, what):
    global fails, total
    total += 1
    print(("  ok   " if ok else "  FAIL ") + what)
    if not ok:
        fails += 1


def extract_function(name):
    """The function's text, brace-counted from its definition to the closing brace at column 0."""
    text = PASS.read_text()
    start = text.index(f"\n{name}() {{")
    depth, i = 0, text.index("{", start)
    while True:
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                return text[start + 1:i + 1]
        i += 1


def run_mark(outdir, phase):
    driver = pathlib.Path(outdir) / "driver.sh"
    driver.write_text(
        "set -euo pipefail\n"
        'log() { printf "LOG %s\\n" "$*" >&2; }\n'
        'OUT="$1"\n'
        + extract_function("phase_mark")
        + '\nphase_mark "$2"\n'
    )
    return subprocess.run(["bash", str(driver), str(outdir), phase],
                          capture_output=True, text=True)


def lane(tmp, serial, offset):
    out = pathlib.Path(tmp) / "out-control"
    out.mkdir(parents=True, exist_ok=True)
    (out / "serial.log").write_text(serial)
    if offset is not None:
        (out / "image-serial-offset.txt").write_text(str(offset) + "\n")
    return out


def main():
    print("phase_mark writes the guest's own clock, appends, and refuses to guess")

    # 1. The image stage's clock, not the base VM's: the base lines sit before the offset.
    base = "[ 9999.123456] Booting Linux on physical CPU 0x0\n[10001.000000] base VM line\n"
    image = "[  612.400000] init: processing action (sys.boot_completed=1)\n"
    with tempfile.TemporaryDirectory() as tmp:
        out = lane(tmp, base + image, len(base.encode()))
        res = run_mark(out, "boot-completed")
        lines = (out / "phases.txt").read_text().splitlines()
        check(res.returncode == 0, "a readable clock exits 0")
        check(lines == ["612.400000\tboot-completed"],
              f"the image-stage uptime is recorded, not the base VM's: {lines}")
        check("phase boot-completed at guest uptime 612.400000s" in res.stderr,
              "the boundary is said out loud in the pass log")

        # 2. Appended, never rewritten.
        run_mark(out, "pass-end")
        lines = (out / "phases.txt").read_text().splitlines()
        check(lines == ["612.400000\tboot-completed", "612.400000\tpass-end"],
              f"a second boundary is appended, the first is untouched: {lines}")

    # 3. No readable clock: nothing is written, and the pass says why.
    with tempfile.TemporaryDirectory() as tmp:
        out = lane(tmp, "no clock prefix on this line\n", None)
        res = run_mark(out, "boot-completed")
        check(res.returncode == 0, "an unreadable clock does not fail the pass")
        check(not (out / "phases.txt").exists() or not (out / "phases.txt").read_text().strip(),
              "no boundary is written when no guest clock was read")
        check("no guest clock readable" in res.stderr, "the pass log says the boundary is missing")

    # 4. No serial log at all is the same refusal, not a crash.
    with tempfile.TemporaryDirectory() as tmp:
        out = pathlib.Path(tmp) / "out-control"
        out.mkdir()
        res = run_mark(out, "pass-end")
        check(res.returncode == 0, "a missing serial log does not fail the pass")
        check(not (out / "phases.txt").exists(), "and writes no boundary")

    # 5. The real check reads what the writer wrote: header ignored, three boundaries parsed.
    with tempfile.TemporaryDirectory() as tmp:
        out = lane(tmp, base + image, len(base.encode()))
        (out / "phases.txt").write_text(
            "# A9 phase boundaries: <guest uptime in seconds> <phase>, appended as each is crossed\n")
        run_mark(out, "boot-completed")
        with open(out / "phases.txt", "a") as fh:
            fh.write("0.0\tvm-start\n2700.500000\tpass-end\n")
        res = subprocess.run([sys.executable, str(CHECK), str(out)], capture_output=True, text=True)
        check(res.returncode == 1, "the check refuses a record with no settle end")
        check("PHASE-END-UNKNOWN" in res.stderr, "and names the boundary that is missing")
        check("PHASE-UNPARSEABLE" not in res.stderr,
              "the writer's header line is a comment to the check, not a bad line")
        check("PHASE-CAP-OVER" not in res.stderr,
              "and no budget is judged while a boundary is missing: the record is refused first")

        # 6. A full four-boundary record, in the writer's own format, passes.
        (out / "phases.txt").write_text(
            "# A9 phase boundaries: <guest uptime in seconds> <phase>, appended as each is crossed\n"
            "0.0\tvm-start\n"
            "612.400000\tboot-completed\n"
            "2412.400000\tsettle-end\n"
            "2412.400000\tpass-end\n")
        res = subprocess.run([sys.executable, str(CHECK), str(out)], capture_output=True, text=True)
        last = (res.stdout.strip().splitlines() or res.stderr.strip().splitlines() or [""])[-1]
        check(res.returncode == 0, f"a complete record passes the real check: {last}")

    print()
    print(f"{total - fails}/{total} cases behaved")
    return 0 if fails == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
