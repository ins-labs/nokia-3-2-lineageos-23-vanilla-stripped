#!/usr/bin/env python3
"""The capture stage photographs a real Settings surface, and the animation is not a veto.

Why this changed: the gate used to refuse a screencap whenever init.svc.bootanim was running. Run
50810873822 shows what that costs. The window loop found a real Settings window at attempts 1-3 -
settings_window=yes, component com.android.settings/.Settings$MyDeviceInfoActivity, settings=20, at
uptimes 822, 840 and 857 - and every one was thrown away because init.svc.bootanim read running.
The animation then outlived Settings: it stopped at 925, and by then the only Settings-owned window
left was com.android.settings/.FallbackHome, then plain Home. The lane ended with HARNESS-WIN-FAIL
and no frame at all.

Whether a frame is the page or an animation frame is decided on the pixels by the host
(scripts/check-frame.py), not by a property read in the guest. So capture_gate() now refuses only
when there is no Settings surface to photograph, and says so:
HARNESS-WIN-capture-refused attempt=<n> reason=no-settings-surface bootanim_svc=<state> uptime=<t>.

This runs the real function out of scripts/harness-vendor/harness-win.sh with a shimmed say, and
asserts the shape of the capture path around it.
"""
import os, pathlib, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "harness-vendor" / "harness-win.sh"


def extract_function(text, name):
    start = text.index(f"{name}() {{")
    end = text.index("\n}\n", start) + 3
    return text[start:end]


def run_gate(surface, anim="running", attempt="3"):
    tmp = pathlib.Path(tempfile.mkdtemp())
    funcs = extract_function(SCRIPT.read_text(), "capture_gate")
    (tmp / "func.sh").write_text('say() { printf "%s\\n" "$*" >> "$SAYLOG"; }\n' + funcs)
    saylog = tmp / "say.txt"
    saylog.write_text("")
    env = dict(os.environ, SAYLOG=str(saylog))
    out = subprocess.run(["sh", "-c", '. "$1"; capture_gate "$2" "$3" "$4"; printf "rc=%s\\n" "$?"',
                          "sh", str(tmp / "func.sh"), attempt, surface, anim],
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

    # The case that cost run 50810873822 its frame: a real surface under a running animation.
    rc, lines, out = run_gate("yes", "running")
    check("surface present, animation running: the capture is allowed", rc == "0" and not lines,
          f"rc={rc} lines={lines} {out.stderr.strip()[:120]}")
    rc, lines, _ = run_gate("yes", "stopped")
    check("surface present, animation stopped: the capture is allowed", rc == "0" and not lines,
          f"rc={rc} lines={lines}")

    for anim in ("running", "stopped", "", "unset"):
        rc, lines, _ = run_gate("no", anim)
        check(f"no surface (animation {anim or 'empty'}): the gate refuses", rc == "1", f"rc={rc}")
        check(f"no surface (animation {anim or 'empty'}): one line naming the reason",
              len(lines) == 1 and lines[0].startswith("HARNESS-WIN-capture-refused attempt=3 reason=no-settings-surface"),
              str(lines))
        check(f"no surface (animation {anim or 'empty'}): the line carries the animation state and an uptime",
              lines and f"bootanim_svc={anim or 'unset'}" in lines[0] and "uptime=" in lines[0], str(lines))

    text = SCRIPT.read_text()
    check("the animation is no longer a refusal reason",
          "reason=bootanim-running" not in text)
    call = text.index('capture_gate "$n" "$([ -n "$surface_now" ] && echo yes || echo no)"')
    check("the gate is called inside the capture loop",
          call > text.index("while [ \"$n\" -lt 6 ]; do"))
    check("the gate is called after the SURFACE line",
          call > text.index("HARNESS-WIN-SURFACE attempt=$n"))
    check("the gate is called immediately before the screencap",
          call < text.index("/system/bin/screencap -p /data/local/tmp/harness-win.tmp"))
    check("the gate decides on a Settings surface read at capture time",
          'surface_now=$(dumpsys window windows 2>/dev/null | real_settings_window)' in text)
    check("a refusal continues to the next attempt instead of ending the lane",
          'capture_gate "$n" "$([ -n "$surface_now" ] && echo yes || echo no)" "$(getprop init.svc.bootanim)" || continue' in text)
    check("the existing markers are untouched",
          "HARNESS-WIN-SCREENCAP attempt=$n" in text and "HARNESS-WIN-SURFACE attempt=$n" in text
          and "HARNESS-WIN-capture-failed attempt=$n" in text)

    print(f"{fails} failing")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
