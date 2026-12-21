#!/usr/bin/env python3
"""The window loop prints the focus, the owning app and the user-unlock state per attempt.

Why this exists: Moos asked which activity has focus, which app owns it, and whether the user is
unlocked, and no artifact we hold can answer it. Nothing in this script asked the first two from a
source that survived the filter, and nothing asked the third at all.

- The HARNESS-WIN-ACTIVITY dump greps for mResumedActivity and topResumedActivity and then runs
  `head -3 | cut -c1-400`. In run 50810873822 that printed three Task lines and nothing else, so a
  resumed-activity line, if the guest printed one, was dropped before it reached the console.
- mCurrentFocus, mFocusedApp, `cmd user is-user-unlocked 0` and `pidof com.android.settings`
  appeared nowhere in the script, and appear nowhere in serial.log or guest-logcat.txt of that
  artifact: 0 occurrences of each.

So HARNESS-WIN-PROBE prints all of it once per attempt, at the same uptime as the WINDOW-TRY line
it belongs to, with `none` where a field is empty and `source=` saying whether the window dump or a
separate `dumpsys window` answered.
"""
import os, pathlib, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "harness-vendor" / "harness-win.sh"


def extract_function(text, name):
    start = text.index(f"{name}() {{")
    end = text.index("\n}\n", start) + 3
    return text[start:end]


def run_sh(body, stdin_text=""):
    tmp = pathlib.Path(tempfile.mkdtemp())
    funcs = extract_function(SCRIPT.read_text(), "probe_field") + extract_function(SCRIPT.read_text(), "focus_line")
    (tmp / "func.sh").write_text(funcs)
    (tmp / "stdin.txt").write_text(stdin_text)
    with open(tmp / "stdin.txt") as fh:
        out = subprocess.run(["sh", "-c", '. "$1"; ' + body, "sh", str(tmp / "func.sh")],
                             capture_output=True, text=True, stdin=fh)
    return out.returncode, out.stdout.strip(), out.stderr.strip()


def main():
    text = SCRIPT.read_text()
    fails = 0

    def check(name, ok, detail=""):
        nonlocal fails
        print(("PASS " if ok else "FAIL ") + name + (f": {detail}" if detail else ""))
        if not ok:
            fails += 1

    rc, out, _ = run_sh('probe_field ""')
    check("an empty value prints none", rc == 0 and out == "none", f"out={out!r}")
    rc, out, _ = run_sh('probe_field "mCurrentFocus=Window{1 u0 com.android.settings}"')
    check("a value is printed unchanged", out == "mCurrentFocus=Window{1 u0 com.android.settings}", f"out={out!r}")

    dump = ("  mCurrentFocus=Window{2f1 u0 com.android.settings/com.android.settings.Settings}\n"
            "  mFocusedApp=ActivityRecord{9a2 u0 com.android.settings/.Settings t42}\n"
            "  * Task{11a2b79 #1 type=home}\n")
    rc, out, _ = run_sh("focus_line mCurrentFocus", dump)
    check("the focus line is taken out of a dump", "mCurrentFocus=Window{2f1" in out, f"out={out!r}")
    rc, out, _ = run_sh("focus_line mFocusedApp", dump)
    check("the focused-app line is taken out of a dump", "mFocusedApp=ActivityRecord{9a2" in out, f"out={out!r}")
    rc, out, _ = run_sh("focus_line mCurrentFocus", dump)
    check("it takes one line, not the block", out.count(chr(10)) == 0, f"out={out!r}")
    rc, out, _ = run_sh("focus_line mCurrentFocus", "no focus here\n")
    check("an absent line yields nothing, so probe_field can say none", out == "", f"out={out!r}")

    probe = [l for l in text.splitlines() if "HARNESS-WIN-PROBE attempt=" in l]
    check("there is exactly one probe line", len(probe) == 1, str(len(probe)))
    line = probe[0] if probe else ""
    for field in ("focus=", "focused_app=", "user_unlocked=", "settings_pid=", "source=", "uptime="):
        check(f"the probe line carries {field.rstrip('=')}", field in line, line[:160])
    check("the probe runs inside the attempt loop",
          text.index("HARNESS-WIN-PROBE attempt=") > text.index('while [ "$attempt" -lt 18 ]; do'))
    check("it prints after the WINDOW-TRY line",
          text.index("HARNESS-WIN-PROBE attempt=") > text.index("HARNESS-WIN-WINDOW-TRY attempt=$attempt"))
    check("it does not ask cmd for a subcommand this image lacks",
          "cmd user is-user-unlocked" not in text)
    check("it reads the unlock state from the property and then dumpsys user",
          "sys.user.0.ce_available" in text and "dumpsys user" in text)
    check("an unreadable unlock state says UNKNOWN, never the shell error",
          "printf 'UNKNOWN'" in text and "user_unlocked_source=" in text)
    check("it asks for the Settings pid", "pidof com.android.settings" in text)
    check("it reads the focus lines from the dump the loop already took",
          'printf \'%s\\n\' "$WIN_DUMP" | focus_line mCurrentFocus' in text)
    check("it falls back to one dumpsys window and says so",
          "probe_src=dumpsys_window" in text and "probe_src=win_dump" in text)
    check("the existing markers are untouched",
          "HARNESS-WIN-WINDOW-TRY attempt=$attempt" in text and "HARNESS-WIN-WINDOWS-COUNT attempt=$attempt" in text)

    print(f"{fails} failing")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
