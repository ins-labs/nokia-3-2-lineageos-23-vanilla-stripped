#!/usr/bin/env python3
"""The capture stage refuses to screencap while the boot animation is running.

Why this exists: the window loop's gate asks for a Settings window with a surface and for
init.svc.bootanim != running, but it is a poll, not an instant. It can pass on one attempt and the
animation can be back before the picture is taken, and the capture stage runs minutes after the
loop in any case. A boot animation carried out as "the Settings frame" is the one failure this
whole lane exists to avoid, and nothing in the capture stage was checking for it.

So capture_gate() is called immediately before the screencap and refuses with a printed reason:
HARNESS-WIN-capture-refused attempt=<n> reason=bootanim-running bootanim_svc=running uptime=<t>.

This runs the real function out of scripts/harness-vendor/harness-win.sh with a shimmed say, and
also asserts the shape of the capture loop: one call site, between the SURFACE line and the
screencap, and a refusal that continues to the next attempt rather than ending the lane.
"""
import os, pathlib, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "harness-vendor" / "harness-win.sh"


def extract_function(text, name):
    start = text.index(f"{name}() {{")
    end = text.index("\n}\n", start) + 3
    return text[start:end]


def run_gate(anim, attempt="3"):
    tmp = pathlib.Path(tempfile.mkdtemp())
    funcs = extract_function(SCRIPT.read_text(), "capture_gate")
    (tmp / "func.sh").write_text('say() { printf "%s\\n" "$*" >> "$SAYLOG"; }\n' + funcs)
    saylog = tmp / "say.txt"
    saylog.write_text("")
    env = dict(os.environ, SAYLOG=str(saylog))
    out = subprocess.run(["sh", "-c", '. "$1"; capture_gate "$2" "$3"; printf "rc=%s\\n" "$?"',
                          "sh", str(tmp / "func.sh"), attempt, anim],
                         capture_output=True, text=True, env=env)
    rc = out.stdout.strip().rsplit("=", 1)[-1]
    return rc, saylog.read_text().splitlines(), out


def main():
    fails = 0

    def check(name, ok, detail=""):
        nonlocal fails
        print(("PASS " if ok else "FAIL ") + name + (f": {detail}" if detail else ""))
        if not ok:
            fails += 1

    rc, lines, out = run_gate("running")
    check("running animation: the gate refuses", rc == "1", f"rc={rc} {out.stderr.strip()[:120]}")
    check("running animation: exactly one refusal line", len(lines) == 1, str(lines))
    check("running animation: the line names the reason and the service state",
          lines and lines[0].startswith("HARNESS-WIN-capture-refused attempt=3 reason=bootanim-running bootanim_svc=running"),
          str(lines))
    check("running animation: the line carries an uptime", lines and "uptime=" in lines[0], str(lines))

    for state in ("stopped", "", "unset"):
        rc, lines, _ = run_gate(state)
        check(f"animation {state or 'empty'}: the gate allows the capture", rc == "0" and not lines,
              f"rc={rc} lines={lines}")

    text = SCRIPT.read_text()
    call = text.index('capture_gate "$n" "$(getprop init.svc.bootanim)"')
    check("the gate is called inside the capture loop",
          call > text.index("while [ \"$n\" -lt 6 ]; do"))
    check("the gate is called after the SURFACE line",
          call > text.index("HARNESS-WIN-SURFACE attempt=$n"))
    check("the gate is called immediately before the screencap",
          call < text.index("/system/bin/screencap -p /data/local/tmp/harness-win.tmp"))
    check("a refusal continues to the next attempt instead of ending the lane",
          'capture_gate "$n" "$(getprop init.svc.bootanim)" || continue' in text)
    check("the existing markers are untouched",
          "HARNESS-WIN-SCREENCAP attempt=$n" in text and "HARNESS-WIN-SURFACE attempt=$n" in text
          and "HARNESS-WIN-capture-failed attempt=$n" in text)

    total = 12
    print(f"{total - fails}/{total} cases pass")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
