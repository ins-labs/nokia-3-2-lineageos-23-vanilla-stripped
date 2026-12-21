#!/usr/bin/env python3
"""The Settings intent is fired after the animation stops, not before it, and re-fired after a loss.

Why this exists: run 50799549366 launched Settings once, before the loop, while the boot animation
was still running. Attempts 1 and 2 at uptime 779 and 796 did have a real Settings window with a
surface - settings_window=yes - and the gate refused both on bootanim_svc=running, correctly. The
animation stopped at 878, and from attempt 6 to attempt 18, thirteen consecutive attempts with the
animation stopped, Settings never appeared again. The one real window the lane ever produced was
spent on an animation that had not finished.

So the intent now waits: clear_setup_wizard() still clears the wizard and prints its before/after
lines, but it does not start Settings. The loop calls maybe_start_settings() every poll, which
fires the start once the animation has stopped (via=bootanim-stopped) and again after a
window-service loss (via=ss-return). The gate itself is untouched.

This runs the real function out of scripts/harness-vendor/harness-win.sh with a shimmed am and say,
and also asserts the shape of the loop: one call site, before the dump, and the accept test intact.
"""
import os, pathlib, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "harness-vendor" / "harness-win.sh"


def extract_function(text, name):
    start = text.index(f"{name}() {{")
    end = text.index("\n}\n", start) + 3
    return text[start:end]


def run_sequence(steps):
    """steps: (attempt, anim, ss, service_lost). started/service_lost are carried like the loop."""
    tmp = pathlib.Path(tempfile.mkdtemp())
    # The gate now depends on the focus helpers, so they come along; a function that calls an
    # undefined helper waits out its bound instead of failing, which is a hang, not a failure.
    funcs = "".join(extract_function(SCRIPT.read_text(), n) + "\n" for n in
                    ("probe_field", "focus_line", "window_focus_now", "focus_window_is_launcher",
                     "app_is_placeholder", "maybe_start_settings"))
    funcs = funcs.replace("/system/bin/am ", "am ")
    # The gate reads the focused window before it fires, so the shim has to answer that too: a
    # launcher window holding input focus is the ready state. Without it the bounded wait spends
    # its 300 seconds here, which is what this suite caught the first time it ran.
    funcs = funcs.replace("/system/bin/dumpsys", "dumpsys")
    (tmp / "func.sh").write_text('say() { printf "%s\\n" "$*" >> "$SAYLOG"; }\n' + funcs)
    bindir = tmp / "bin"
    bindir.mkdir()
    am = bindir / "am"
    am.write_text('#!/bin/sh\necho "$*" >> "$AMLOG"\necho "Starting: Intent { act=$3 }"\n')
    am.chmod(0o755)
    dumpsys = bindir / "dumpsys"
    dumpsys.write_text('#!/bin/sh\n'
                       'echo "  mCurrentFocus=Window{2f1 u0 com.android.launcher3/.uioverrides.QuickstepLauncher}"\n'
                       'echo "  mFocusedApp=ActivityRecord{9a2 u0 com.android.launcher3/.uioverrides.QuickstepLauncher t6}"\n')
    dumpsys.chmod(0o755)
    saylog, amlog = tmp / "say.txt", tmp / "am.txt"
    saylog.write_text("")
    amlog.write_text("")
    env = dict(os.environ, PATH=bindir.as_posix() + ":" + os.environ["PATH"],
               SAYLOG=str(saylog), AMLOG=str(amlog))
    calls = "".join(
        f'service_lost={lost}\nmaybe_start_settings {a} {anim} {ss} {lost}\n'
        for a, anim, ss, lost in steps)
    script = '. "$1"\nstarted=no; service_lost=no\n' + calls
    out = subprocess.run(["sh", "-c", script, "sh", str(tmp / "func.sh")],
                         capture_output=True, text=True, env=env)
    return saylog.read_text().splitlines(), amlog.read_text().splitlines(), out


def main():
    fails = 0

    def check(name, ok, detail=""):
        nonlocal fails
        print(("PASS " if ok else "FAIL ") + name + (f": {detail}" if detail else ""))
        if not ok:
            fails += 1

    # The lane's own shape: animation running for five polls, stops at the sixth, a framework
    # death and return at the seventh, then healthy polls.
    steps = [
        (1, "running", "3339", "no"),
        (2, "running", "3339", "no"),
        (3, "running", "none", "no"),
        (4, "running", "5758", "yes"),
        (5, "running", "5758", "yes"),
        (6, "stopped", "5758", "yes"),   # animation stops: one start, the loss is cleared with it
        (7, "stopped", "5758", "no"),
        (8, "stopped", "9000", "yes"),   # framework death and return: one re-fire
        (9, "stopped", "9000", "no"),
    ]
    lines, am_calls, proc = run_sequence(steps)
    check("function runs without error", proc.returncode == 0, proc.stderr.strip()[:200])
    check("no start while the animation is running",
          not any("via=bootanim-stopped" in l for l in lines if "attempt=1 " in l or "attempt=2 " in l),
          str(lines))
    check("one start when the animation stops, at that attempt",
          [l.split()[1] for l in lines if "via=bootanim-stopped" in l] == ["attempt=6"], str(lines))
    check("one re-fire after the window service returns",
          [l.split()[1] for l in lines if "via=ss-return" in l] == ["attempt=8"], str(lines))
    check("exactly two starts in the whole sequence", len(am_calls) == 2, f"got={len(am_calls)}")
    check("never started into a dead framework",
          not any("ss=none" in l for l in lines), str(lines))
    check("no second start for the animation trigger", len([l for l in lines if "bootanim-stopped" in l]) == 1)

    text = SCRIPT.read_text()
    check("the pre-window start is gone, replaced by a deferred line",
          "HARNESS-WIN-AM attempt=pre-window deferred=bootanim" in text
          and "HARNESS-WIN-AM attempt=pre-window $(" not in text)
    check("the start call sits inside the attempt loop",
          text.index('maybe_start_settings "$attempt"') > text.index('while [ "$attempt" -lt 18 ]; do'))
    check("the start call comes before the dump, so the next poll sees the window",
          text.index('maybe_start_settings "$attempt"') < text.index("  window_dump || true"))
    check("the accept test is unchanged",
          'if [ -n "$surface" ] && [ "${anim:-}" != running ]; then' in text)
    check("a window-service loss is remembered from the dump",
          'service_lost=yes' in text and "Can't find service: window" in text)
    wtry = [l for l in text.splitlines() if "HARNESS-WIN-WINDOW-TRY attempt=" in l][0]
    check("WINDOW-TRY keeps its fields",
          "windows=[${titles:-none}]" in wtry and "bootanim_svc=${anim:-unset}" in wtry
          and "settings_window=$([ -n \"$surface\" ] && echo yes || echo no)" in wtry)

    total = 13
    print(f"{total - fails}/{total} cases pass")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
