#!/usr/bin/env python3
"""A lane owes its reader two files on every exit, not on one path through the script.

win-evidence.txt was written at run-pass.sh:701, inside the block that opens at :675 and after the
capture verdict at :665: a pass killed by the stream gate before that point shipped no
win-evidence.txt at all, and harness.yml:516 lists it in the artifact, so its absence read as
"never created". exit-code.txt came from a trap at :40 that `trap cleanup EXIT` at :121 replaced,
so after the VM stage started the pass shipped no exit-code.txt either - and with it went the die
reason.

This runs the real write_exit_code, win_evidence and on_exit out of scripts/run-pass.sh, with the
pass's own cwd, through a real EXIT trap, and checks both files for a lane that died before the
capture verdict and for one that finished it.
"""
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/run-pass.sh"
FUNCS = ("write_exit_code", "win_evidence", "on_exit")


def extract(name):
    text = SCRIPT.read_text()
    start = text.index(f"{name}() {{")
    end = text.index("\n}\n", start) + 3
    return text[start:end]


def run_case(out, exit_code=7, die_reason="the stream gate stopped the pass at boot",
             extra=""):
    """Run the real functions behind a real EXIT trap, from the pass's cwd."""
    tmp = pathlib.Path(tempfile.mkdtemp())
    try:
        (tmp / "funcs.sh").write_text("\n".join(extract(n) for n in FUNCS))
        script = ('. "$1"; trap on_exit EXIT; OUT="$2"; DIE_REASON="$3"; %s exit %d'
                  % (extra, exit_code))
        proc = subprocess.run(["bash", "-c", script, "bash", str(tmp / "funcs.sh"),
                               str(out), die_reason],
                              cwd=ROOT / "scripts", capture_output=True, text=True)
        return proc
    finally:
        shutil.rmtree(tmp)


def evidence(out):
    p = pathlib.Path(out) / "win-evidence.txt"
    if not p.exists():
        return None
    fields = {}
    for line in p.read_text().splitlines():
        if line.startswith("#"):
            continue
        # `key: value`, or `key=value detail=...` where the detail itself may contain ": ".
        if "=" in line and (": " not in line or line.index("=") < line.index(": ")):
            k, v = line.split("=", 1)
            fields[k] = v
        elif ": " in line:
            k, v = line.split(": ", 1)
            fields[k] = v
    return fields


def main():
    fails = 0
    total = 0

    def check(name, ok, detail):
        nonlocal fails, total
        total += 1
        print(("PASS " if ok else "FAIL ") + f"{name}: {detail}")
        fails += 0 if ok else 1

    # A lane killed by the stream gate: a window line, no capture, no pixel verdict, no cleanup
    # function defined yet (the trap is installed before cleanup exists).
    out = pathlib.Path(tempfile.mkdtemp()) / "out-candidate"
    (out / "hostshare").mkdir(parents=True)
    (out / "serial.log").write_text(
        "[  330.11] HARNESS-WIN-WINDOW attempt=18 state=found component=com.android.settings/"
        "com.android.settings.homepage.DeepLinkHomepageActivity\n"
        "[  334.02] HARNESS-WIN-ACTIVITY topResumedActivity=none\n"
        "[  334.03] HARNESS-WIN-FOCUS attempt=stall resumed=[none] focus=[none]\n"
        "[  336.00] HARNESS-WIN-settings-not-resumed attempt=1 before=[none] focus=[none]\n")
    (out / "milestones.txt").write_text(
        "2026-12-21T14:49:35Z stream-gate hardstop starts=2 ends=1\n")
    proc = run_case(out)
    ev = evidence(out)
    code = out / "exit-code.txt"
    check("exit before the capture verdict still writes exit-code.txt",
          proc.returncode == 7 and code.exists()
          and "rc=7" in code.read_text() and "stream gate" in code.read_text(),
          f"proc_rc={proc.returncode} exit_code={code.read_text() if code.exists() else 'missing'}")
    check("exit before the capture verdict still writes win-evidence.txt",
          ev is not None and ev.get("pixel_check", "").startswith("absent")
          and ev.get("png_line", "").startswith("ABSENT")
          and ev.get("capture_rc") == "0",
          f"evidence={ev}")
    check("the evidence file names the absent pieces rather than omitting them",
          ev is not None and "HARNESS-WIN-FOCUS" in ev.get("focus_line", "")
          and "HARNESS-WIN-ACTIVITY" in ev.get("activity_line", "")
          and "hardstop" in ev.get("stream_gate", ""),
          f"focus={ev and ev.get('focus_line')} activity={ev and ev.get('activity_line')} "
          f"gate={ev and ev.get('stream_gate')}")

    # A lane that finished its capture: the pixel verdict is a pass only when the checker itself
    # exited 0, and the file carries the focus fact and the PNG.
    out2 = pathlib.Path(tempfile.mkdtemp()) / "out-control"
    (out2 / "hostshare").mkdir(parents=True)
    (out2 / "hostshare/guest-settings.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"x" * 500)
    (out2 / "serial.log").write_text(
        # the window the capture asked for, found: without this line a pixel verdict describes
        # whatever frame was grabbed, and run 51033133420 is why that is now refused
        "[  899.00] HARNESS-WIN-WINDOW attempt=3 state=found "
        "component=com.android.settings/.Settings$DeviceInfoActivity\n"
        "[  900.01] HARNESS-WIN-ACTIVITY topResumedActivity=ActivityRecord{u0 "
        "com.android.settings/.Settings$DeviceInfoActivity t42}\n"
        "[  900.02] HARNESS-WIN-FOCUS attempt=1 resumed=[topResumedActivity=...] "
        "focus=[mCurrentFocus=Window{abc u0 com.android.settings/.Settings$DeviceInfoActivity}]\n"
        "[  900.03] HARNESS-WIN-PNG bytes=42072 w=720 h=1440 hash=deadbeef\n"
        "[  901.00] HARNESS-WIN-SIZE attempt=1 bytes=42072 resumed_settings=yes\n")
    (out2 / "milestones.txt").write_text(
        "2026-12-21T15:00:00Z win-png-pixels rc=0 verdict=pass reason=clean-page: page drawn\n")
    proc = run_case(out2, exit_code=0, die_reason="")
    ev2 = evidence(out2)
    check("a finished capture writes pixel_check=pass with its rc",
          ev2 is not None and ev2.get("pixel_check", "").startswith("pass")
          and "rc=0" in ev2.get("pixel_check", ""),
          f"pixel_check={ev2 and ev2.get('pixel_check')}")
    check("the evidence file carries the focus fact and the PNG",
          ev2 is not None and "mCurrentFocus" in ev2.get("focus_line", "")
          and "topResumedActivity" in ev2.get("activity_line", "")
          and "bytes=508" in ev2.get("png_file", ""),
          f"focus={ev2 and ev2.get('focus_line')} png={ev2 and ev2.get('png_file')}")
    check("exit-code.txt says a clean exit is not a die",
          (out2 / "exit-code.txt").exists()
          and "completed without die" in (out2 / "exit-code.txt").read_text(),
          (out2 / "exit-code.txt").read_text() if (out2 / "exit-code.txt").exists() else "missing")

    # A pixel verdict with no window line is not a pass. Run 51033133420 recorded
    # window_state=missing with the launcher focused and the gate still said reason=clean-page;
    # that must not be able to happen again.
    out5 = pathlib.Path(tempfile.mkdtemp()) / "out-control"
    (out5 / "hostshare").mkdir(parents=True)
    (out5 / "hostshare/guest-settings.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"x" * 500)
    (out5 / "serial.log").write_text(
        "[  900.01] HARNESS-WIN-ACTIVITY topResumedActivity=none\n"
        "[  900.02] HARNESS-WIN-FOCUS mCurrentFocus=Window{6c749db u0 "
        "com.android.launcher3/com.android.launcher3.uioverrides.QuickstepLauncher}\n"
        "[  900.03] HARNESS-WIN-PNG bytes=42072 w=720 h=1440 hash=deadbeef\n")
    (out5 / "milestones.txt").write_text(
        "2026-12-22T12:59:20Z win-png-pixels rc=0 verdict=pass reason=clean-page\n")
    run_case(out5, exit_code=0, die_reason="")
    ev5 = evidence(out5)
    check("a pixel verdict with no window line is a fail, and says which",
          ev5 is not None and ev5.get("pixel_check", "").startswith("fail")
          and "no-window-line" in ev5.get("pixel_check", ""),
          f"pixel_check={ev5 and ev5.get('pixel_check')}")

    # The same, for the shape lane-7 actually wrote: a window line that says the window was
    # never found.
    out6 = pathlib.Path(tempfile.mkdtemp()) / "out-control"
    (out6 / "hostshare").mkdir(parents=True)
    (out6 / "serial.log").write_text(
        "[  900.00] HARNESS-WIN-WINDOW attempt=18 state=missing component=none\n"
        "[  900.02] HARNESS-WIN-FOCUS mCurrentFocus=Window{6c749db u0 "
        "com.android.launcher3/com.android.launcher3.uioverrides.QuickstepLauncher}\n")
    (out6 / "milestones.txt").write_text(
        "2026-12-22T12:59:20Z win-png-pixels rc=0 verdict=pass reason=clean-page\n")
    run_case(out6, exit_code=0, die_reason="")
    ev6 = evidence(out6)
    check("a pixel verdict on window_state=missing is a fail, and quotes the window line",
          ev6 is not None and ev6.get("pixel_check", "").startswith("fail")
          and "window_state=missing" in ev6.get("pixel_check", ""),
          f"pixel_check={ev6 and ev6.get('pixel_check')}")

    # A checker that never ran must not read as a pass, however the milestone is worded.
    out3 = pathlib.Path(tempfile.mkdtemp()) / "out-candidate"
    (out3 / "hostshare").mkdir(parents=True)
    (out3 / "serial.log").write_text(
        # a real window, so this case decides the rc=4 path and not the missing-window one
        "[  0.90] HARNESS-WIN-WINDOW attempt=2 state=found component=com.android.settings/.Settings\n"
        "[  1.00] HARNESS-WIN-PNG bytes=42072 w=720 h=1440\n")
    (out3 / "milestones.txt").write_text(
        "2026-12-21T15:00:00Z win-png-pixels rc=4 frame-check-missing "
        "path=/mnt/romtest/scripts/check-frame.py\n")
    run_case(out3)
    ev3 = evidence(out3)
    check("a frame checker that never ran is not a pass",
          ev3 is not None and ev3.get("pixel_check", "").startswith("fail")
          and "rc=4" in ev3.get("pixel_check", ""),
          f"pixel_check={ev3 and ev3.get('pixel_check')}")

    # The trap still does the work cleanup used to do, and keeps the pass's exit code.
    out4 = pathlib.Path(tempfile.mkdtemp()) / "out-control"
    (out4 / "hostshare").mkdir(parents=True)
    (out4 / "serial.log").write_text("[  1.00] HARNESS-WIN-PNG bytes=1 w=1 h=1\n")
    (out4 / "milestones.txt").write_text("")
    proc = run_case(out4, exit_code=3, die_reason="tests failed",
                    extra=('cleanup() { echo ran > "$OUT/cleanup-ran"; }; '
                           'sleep 30 >/dev/null 2>&1 & echo $! > "$OUT/logcat.pid"; '
                           'LOGCAT_PID=$(cat "$OUT/logcat.pid");'))
    pid = int((out4 / "logcat.pid").read_text().strip())
    alive = True
    for _ in range(30):                      # TERM is not instant; give it a moment
        stat = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True)
        if stat.returncode != 0 or stat.stdout.strip().startswith("Z"):
            alive = False                    # gone, or an unreaped zombie: it is not running
            break
        time.sleep(0.1)
    check("one exit path still runs cleanup and kills the logcat collector",
          proc.returncode == 3 and (out4 / "cleanup-ran").exists() and not alive,
          f"proc_rc={proc.returncode} cleanup={(out4 / 'cleanup-ran').exists()} logcat_alive={alive}")
    check("the die reason survives the trap",
          "reason=tests failed" in (out4 / "exit-code.txt").read_text(),
          (out4 / "exit-code.txt").read_text().replace("\n", " | "))

    print(f"{total - fails}/{total} cases pass")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
