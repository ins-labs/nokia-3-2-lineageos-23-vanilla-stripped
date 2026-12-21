#!/usr/bin/env python3
"""A framework restart mid-loop must re-arm Settings exactly once per new system_server pid.

Why this exists: on run 50799549366 the second system_server died inside the window loop (attempt 3
read ss=none, winerr="Can't find service: window"), and every attempt after it read
windows=[ShellDropTarget,] with settings_window=no, because the am start fires once as
attempt=pre-window before the loop and the loop only polls. The loop now calls
rearm_after_ss_change() on every attempt; this runs the real function out of
scripts/harness-vendor/harness-win.sh against a sequence of (attempt, ss, settings_window) and
counts both the lines it prints and the am invocations it makes.

Two rate limits are the point, so they get their own cases: a pid that has not changed is not
re-armed, a pid that was already re-armed is not re-armed twice, and a dead framework (ss=none) is
never re-armed. The first attempt is not re-armed either, because the pre-window start just ran.

The only substitution made to the extracted source is the absolute /system/bin/am path, replaced by
`am` so a shim on PATH can count invocations; the decision logic is the shipped text.
"""
import os, pathlib, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/harness-vendor/harness-win.sh"


def extract_function(text, name):
    start = text.index(f"{name}() {{")
    end = text.index("\n}\n", start) + 3
    return text[start:end]


def run_sequence(steps):
    """steps: list of (attempt, ss, settings_window). prev_ss is carried the way the loop carries it."""
    tmp = pathlib.Path(tempfile.mkdtemp())
    funcs = extract_function(SCRIPT.read_text(), "rearm_after_ss_change")
    funcs = funcs.replace("/system/bin/am ", "am ")
    (tmp / "func.sh").write_text(
        'say() { printf "%s\\n" "$*" >> "$SAYLOG"; }\n' + funcs)
    bindir = tmp / "bin"
    bindir.mkdir()
    am = bindir / "am"
    am.write_text("#!/bin/sh\necho \"$*\" >> \"$AMLOG\"\necho \"Starting: Intent { act=$3 }\"\n")
    am.chmod(0o755)
    saylog, amlog = tmp / "say.txt", tmp / "am.txt"
    saylog.write_text("")
    amlog.write_text("")
    env = dict(os.environ, PATH=bindir.as_posix() + ":" + os.environ["PATH"],
               SAYLOG=str(saylog), AMLOG=str(amlog))
    calls = "".join(
        f'prev_ss={prev}\nrearm_after_ss_change {a} {ss} {sw}\nprev_ss={ss}\n'
        for prev, (a, ss, sw) in steps)
    script = '. "$1"\nprev_ss=\n' + calls
    out = subprocess.run(["sh", "-c", script, "sh", str(tmp / "func.sh")],
                         capture_output=True, text=True, env=env)
    return saylog.read_text().splitlines(), amlog.read_text().splitlines(), out


def main():
    # The lane's own sequence: pre-window start, a healthy first attempt, the framework dying
    # (none), a new framework with no Settings, a second poll on the same pid, then Settings
    # finally present, then a third framework.
    steps = [
        ("", (1, "3339", "yes")),    # first attempt, Settings drawn, nothing to re-arm
        ("3339", (2, "3339", "no")),  # same pid, Settings lost: pid did not change, no re-arm
        ("3339", (3, "none", "no")),  # framework dead, never re-arm into a dead system
        ("none", (4, "5758", "no")),  # framework back with a new pid: one re-arm
        ("5758", (5, "5758", "no")),  # same pid again: must not storm
        ("5758", (6, "5758", "yes")),  # Settings present: nothing to do
        ("5758", (7, "9000", "no")),  # third framework: one more re-arm
    ]
    lines, am_calls, proc = run_sequence(steps)
    fails = 0

    def check(name, ok, detail=""):
        nonlocal fails
        print(("PASS " if ok else "FAIL ") + name + (f": {detail}" if detail else ""))
        if not ok:
            fails += 1

    check("function runs without error", proc.returncode == 0, proc.stderr.strip()[:200])
    want = ["HARNESS-WIN-AM attempt=4 via=ss-change ss=5758 Starting: Intent { act=android.settings.DEVICE_INFO_SETTINGS } ",
            "HARNESS-WIN-AM attempt=7 via=ss-change ss=9000 Starting: Intent { act=android.settings.DEVICE_INFO_SETTINGS } "]
    check("exactly two re-arms, for the two new pids", lines == want, f"got={lines}")
    check("one am invocation per re-arm, no storm", len(am_calls) == 2, f"got={len(am_calls)}")
    check("no re-arm on the first attempt", not any("attempt=1 " in l for l in lines), str(lines))
    check("no re-arm into a dead framework", not any("ss=none" in l for l in lines), str(lines))
    check("no second re-arm for the same pid", len([l for l in lines if "ss=5758" in l]) == 1, str(lines))

    text = SCRIPT.read_text()
    loop = text.index('while [ "$attempt" -lt 18 ]; do')
    call = text.find('rearm_after_ss_change "$attempt" "$ss_now" "$settings_window"')
    check("the re-arm call is inside the attempt loop", call > loop)
    check("the re-arm call comes after the accept test",
          call > text.index('win_state=found'))
    check("the re-arm call comes before the poll sleep",
          call < text.index("  sleep 10", call))
    wtry = [l for l in text.splitlines() if "HARNESS-WIN-WINDOW-TRY attempt=" in l][0]
    check("WINDOW-TRY keeps windows=[] and bootanim_svc",
          "windows=[${titles:-none}]" in wtry and "bootanim_svc=${anim:-unset}" in wtry)
    check("WINDOWS-COUNT keeps via=", "via=$WIN_SOURCE" in
          [l for l in text.splitlines() if "HARNESS-WIN-WINDOWS-COUNT attempt=" in l][0])
    check("the pre-window start is still there", "HARNESS-WIN-AM attempt=pre-window" in text)

    total = 11
    print(f"{total - fails}/{total} cases pass")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
