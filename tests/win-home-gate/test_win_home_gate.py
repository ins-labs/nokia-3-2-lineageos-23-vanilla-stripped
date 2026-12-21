#!/usr/bin/env python3
"""Readiness is a launcher window holding input focus, and the framework restart count comes first.

Why this exists: attempt 5 on 50829786045 printed

  HARNESS-WIN-WINDOW-TRY attempt=5 uptime=995 ... placeholder window present, settings=6
  HARNESS-WIN-PROBE attempt=5 mCurrentFocus=null mFocusedApp=ActivityRecord{241536307 u0 com.android.launcher3/.uioverrides.QuickstepLauncher t6}

so the launcher was focused and no window had input focus: a tap had nowhere to land and the
Settings intent had nowhere to arrive. Gating on "the launcher is focused" would fire on that
device. The gate is mCurrentFocus naming a window whose package is a launcher.

The same lane also restarted its framework four times inside 976 guest seconds - 4 system_server
pids, 3 zygote starts, 3 apexd starts - which means the gate cannot be judged on a lane that does
not stay up. restart_census() counts that from the console, in one line, over a stated window.
"""
import pathlib, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "harness-vendor" / "harness-win.sh"
LIB = ROOT / "scripts" / "lib.sh"


def extract(path, name):
    text = path.read_text()
    start = text.index(f"{name}() {{")
    end = text.index("\n}\n", start) + 3
    return text[start:end]


def run_predicate(func_name, value):
    tmp = pathlib.Path(tempfile.mkdtemp())
    f = tmp / "func.sh"
    f.write_text(extract(SCRIPT, func_name) + f'\n{func_name} "$1"\n')
    out = subprocess.run(["sh", str(f), value], capture_output=True, text=True)
    return out.returncode


def run_census(lines):
    tmp = pathlib.Path(tempfile.mkdtemp())
    out = tmp / "out"
    out.mkdir()
    (out / "serial.log").write_text("\n".join(lines) + "\n")
    f = tmp / "func.sh"
    f.write_text('milestone() { printf "%s\\n" "$2 $3" >> "' + str(out / "milestones.txt") + '"; }\n'
                 + extract(LIB, "restart_census") + f'\nrestart_census "{out}"\n')
    res = subprocess.run(["bash", str(f)], capture_output=True, text=True)
    census = ""
    for line in (out / "serial.log").read_text().splitlines():
        if line.startswith("HARNESS-RESTARTS "):
            census = line
    ms = (out / "milestones.txt").read_text() if (out / "milestones.txt").exists() else ""
    return res.returncode, census, ms, res.stderr


def main():
    text = SCRIPT.read_text()
    lib = LIB.read_text()
    fails = 0

    def check(name, ok, detail=""):
        nonlocal fails
        print(("PASS " if ok else "FAIL ") + name + (f": {detail}" if detail else ""))
        if not ok:
            fails += 1

    # The gate predicate, against the real strings from 50829786045.
    check("a null focus is not ready", run_predicate("focus_window_is_launcher", "mCurrentFocus=null") != 0)
    check("a launcher window holding focus is ready",
          run_predicate("focus_window_is_launcher",
                        "mCurrentFocus=Window{2f1 u0 com.android.launcher3/.uioverrides.QuickstepLauncher}") == 0)
    check("the settings placeholder holding focus is not ready",
          run_predicate("focus_window_is_launcher",
                        "mCurrentFocus=Window{3 u0 com.android.settings/.FallbackHome}") != 0)
    check("no focus line at all is not ready", run_predicate("focus_window_is_launcher", "") != 0)

    # The app predicate, which is now only used to label the placeholder, not to gate.
    check("the placeholder app is recognised",
          run_predicate("app_is_placeholder",
                        "mFocusedApp=ActivityRecord{176648055 u0 com.android.settings/.FallbackHome t5}") == 0)
    check("the launcher app is not the placeholder",
          run_predicate("app_is_placeholder",
                        "mFocusedApp=ActivityRecord{241536307 u0 com.android.launcher3/.uioverrides.QuickstepLauncher t6}") != 0)

    # The restart census over a console shaped like the lane's.
    lines = [
        "[    0.000000][    T0] Booting Linux on physical CPU 0x0000000000 [0x000f0510]",
        "[  100.000000][    T1] init: ... started service 'zygote' has pid 900",
        "[  120.000000][    T1] init: ... started service 'apexd' has pid 919",
        "HARNESS-STABILITY system_server=1566 uptime=273",
        "[  300.000000][    T1] init: Control message: Could not find 'aidl/activity' for ctl.interface_start",
        "[  375.870681][    T1] init: Service 'zygote' (pid 900) received SIGKILL",
        "[  378.014458][    T1] init: ... started service 'zygote' has pid 1594",
        "HARNESS-STABILITY system_server=none uptime=529",
        "HARNESS-STABILITY system_server=3405 uptime=561",
        "[  844.337817][    T1] init: ... started service 'apexd' has pid 5921",
        "[  848.000000][    T1] init: Control message: Could not find 'aidl/activity' for ctl.interface_start",
    ]
    rc, census, ms, err = run_census(lines)
    check("the census runs", rc == 0, err[:160])
    check("it prints exactly one line", census.count("HARNESS-RESTARTS") == 1, census[:200])
    for field, want in (("zygote_starts=2", True), ("zygote_kills=1", True), ("system_server_pids=2", True),
                        ("system_server_none=1", True), ("apexd_starts=2", True), ("activity_missing=2", True),
                        ("window=after-image-boot-line-1", True)):
        check(f"the census carries {field}", (field in census) == want, census[:220])
    check("it appends to serial.log rather than printing nowhere", "HARNESS-RESTARTS" in census)
    check("it records a milestone", "restart-census HARNESS-RESTARTS" in ms, ms[:160])

    # Wiring: the markers and fields the lane needs must be in the script.
    check("the window line carries the focus that gates the intent",
          "focus=$(probe_field \"$(printf '%s\\n' \"$WIN_DUMP\" | focus_line mFocusedApp)\")" not in text
          and "focus_line mCurrentFocus" in text)
    check("the window line separates a placeholder window from the placeholder being shown",
          "placeholder_window=" in text and "placeholder_focused=" in text)
    check("fallback_home is gone as a conflated field", "fallback_home=$(" not in text)
    check("the window line carries the settings pid", "settings_pid=$(settings_pid_now)" in text)
    check("the gate waits on a focused launcher window", "while ! focus_window_is_launcher \"$FOCUS_NOW\"" in text)
    check("the wait is bounded and recorded", "HARNESS-WIN-HOME-WAIT" in text and "WIN_HOME_WAIT:-300" in text)
    check("the guest counts the restarts it sees", "HARNESS-WIN-RESTARTS system_server_starts=" in text)
    check("the host counts them from the console", "restart_census() {" in lib and 'restart_census "$out"' in lib)

    print(f"{fails} failing")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
