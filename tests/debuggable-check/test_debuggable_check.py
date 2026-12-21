#!/usr/bin/env python3
"""A base VM that never fires the ro.debuggable=1 actions is a different boot, not a slow one.

Run 50773208489 spent 632 seconds of serial with zero such actions, started adbd at t=544, and
then failed the adb window as though the host were at fault. Healthy base boots fire them in
their first eleven seconds (50758454986: 3, first t=6.46; 50746900288: 5, first t=11.44).

This runs the real debuggable_state() out of scripts/run-pass.sh against canned serial logs, and
checks the gate's threshold arithmetic and that the stage fails on zero rather than noting it.
"""
import pathlib, re, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/run-pass.sh"


def extract(text):
    start = text.index("debuggable_state() {")
    end = text.index("\n}\n", start) + 3
    return text[start:end]


def run_state(serial_text):
    tmp = pathlib.Path(tempfile.mkdtemp())
    (tmp / "func.sh").write_text(extract(SCRIPT.read_text()))
    (tmp / "serial.log").write_text(serial_text)
    out = subprocess.run(["sh", "-c", '. "$1"; debuggable_state "$2"', "sh",
                          str(tmp / "func.sh"), str(tmp)], capture_output=True, text=True)
    return out.stdout.strip()


def gate_fires(serial_last):
    # the same arithmetic the stage uses
    return subprocess.run(["awk", "BEGIN{exit !(%s >= 120)}" % serial_last]).returncode == 0


def main():
    failures = []
    text = SCRIPT.read_text()
    if "the base VM fired no ro.debuggable=1 action" not in text:
        failures.append("the stage does not fail on zero debuggable actions")
    if "base-debuggable" not in text:
        failures.append("the base-debuggable milestone is missing")

    healthy = ("[    6.464035][    T1] init: processing action (ro.debuggable=1 && init)\n"
               "[   11.436221][    T1] init: processing action (ro.debuggable=1 && init)\n"
               "[   58.697349][    T1] init: processing action (ro.debuggable=1)\n"
               "[  632.380599][    T1] init: Untracked process (pid: 3404)\n")
    wrong_boot = ("[   22.864795][  T315] apexd: Found pre-installed APEX\n"
                  "[  632.380599][    T1] init: Untracked process (pid: 3404)\n")
    short_boot = "[   90.100000][    T1] init: Untracked process (pid: 1)\n"

    cases = [
        ("healthy boot reports 3 and the first at 6.46", healthy,
         "debuggable-actions=3 first-debuggable=6.464035 serial-last=632.380599"),
        ("wrong boot reports 0 and no first", wrong_boot,
         "debuggable-actions=0 first-debuggable=none serial-last=632.380599"),
        ("short serial reports 0 but a short last", short_boot,
         "debuggable-actions=0 first-debuggable=none serial-last=90.100000"),
    ]
    passed = 0
    for name, serial, want in cases:
        got = run_state(serial)
        ok = got == want
        print(("PASS " if ok else "FAIL ") + f"{name}: got={got!r} want={want!r}")
        passed += ok
        if not ok:
            failures.append(name)

    gate_cases = [("632.380599", True), ("90.100000", False)]
    for last, want in gate_cases:
        got = gate_fires(last)
        ok = got == want
        print(("PASS " if ok else "FAIL ") + f"gate on serial-last={last}: fires={got} want={want}")
        passed += ok
        if not ok:
            failures.append(f"gate {last}")

    for f in failures:
        print(f"FAIL {f}")
    print(f"{passed}/{len(cases) + len(gate_cases)} cases pass")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
