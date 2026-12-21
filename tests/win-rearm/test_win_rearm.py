#!/usr/bin/env python3
"""The re-arm re-issues the intent when the target activity is absent, not only on a service loss.

Why: on run 50810873822 the intent was delivered on the replacement framework at attempt 7 -
`HARNESS-WIN-AM attempt=7 via=ss-return ss=5854 Starting: Intent { act=android.settings.DEVICE_INFO_SETTINGS }`
- and `com.android.settings/.Settings$MyDeviceInfoActivity` never came back. The framework stayed up
the whole time: ss=5854 from attempt 5 to attempt 18, winerr=none on every one of those polls. The
re-arm's only other trigger was a window-service loss, and there was none, so 18 attempts of polling
followed with nothing asked again, and the post-loop retries only repeated the same intent.

target_activity_present() asks the activity manager whether the target activity is in the dump at
all, and the loop re-issues on that answer when there is still no real Settings surface, bounded by
WIN_REISSUE_MAX (default 3) and printing the reason each time.
"""
import os, pathlib, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "harness-vendor" / "harness-win.sh"


def extract_function(text, name):
    start = text.index(f"{name}() {{")
    end = text.index("\n}\n", start) + 3
    return text[start:end]


def run_present(dump):
    tmp = pathlib.Path(tempfile.mkdtemp())
    func = extract_function(SCRIPT.read_text(), "target_activity_present")
    # The guest's dumpsys lives at /system/bin/dumpsys. Point that one absolute path at the fixture so
    # the real function body runs unchanged; nothing else in it is rewritten.
    func = func.replace("/system/bin/dumpsys", str(tmp / "bin" / "dumpsys"))
    (tmp / "func.sh").write_text(func)
    bindir = tmp / "bin"
    bindir.mkdir()
    (bindir / "timeout").write_text("#!/bin/sh\nshift\nexec \"$@\"\n")
    (bindir / "dumpsys").write_text("#!/bin/sh\ncat \"$DUMP\"\n")
    for f in (bindir / "timeout", bindir / "dumpsys"):
        os.chmod(f, 0o755)
    (tmp / "dump.txt").write_text(dump)
    env = dict(os.environ, PATH=bindir.as_posix() + ":" + os.environ["PATH"], DUMP=str(tmp / "dump.txt"))
    out = subprocess.run(["sh", "-c", '. "$1"; target_activity_present', "sh", str(tmp / "func.sh")],
                         capture_output=True, text=True, env=env)
    return out.returncode, out.stdout.strip(), out.stderr.strip()


def main():
    text = SCRIPT.read_text()
    fails = 0

    def check(name, ok, detail=""):
        nonlocal fails
        print(("PASS " if ok else "FAIL ") + name + (f": {detail}" if detail else ""))
        if not ok:
            fails += 1

    present = ("  * Task{85f62c4 #7 type=standard A=10137:com.android.settings U=0 visible=true}\n"
               "    * ActivityRecord{2b1 u0 com.android.settings/.Settings$MyDeviceInfoActivity t7}\n")
    rc, out, err = run_present(present)
    check("the target activity is found when it is in the dump", rc == 0 and "MyDeviceInfoActivity" in out,
          f"rc={rc} out={out!r} err={err[:100]}")
    absent = ("  * Task{85f62c4 #7 type=standard A=10137:com.android.settings U=0 visible=true}\n"
              "    * ActivityRecord{9c3 u0 com.android.settings/.FallbackHome t7}\n")
    rc, out, _ = run_present(absent)
    check("FallbackHome alone is not the target activity", rc == 0 and out == "", f"out={out!r}")
    rc, out, _ = run_present("")
    check("an empty dump yields nothing", rc == 0 and out == "", f"out={out!r}")

    loop = text[text.index('while [ "$attempt" -lt 18 ]; do'):text.index('\ndone\n', text.index('while [ "$attempt" -lt 18 ]; do'))]
    check("the loop asks the activity manager when there is no surface",
          "target_activity_present" in loop)
    check("the re-issue is bounded", 'reissues' in text and 'REISSUE_MAX' in text and '${WIN_REISSUE_MAX:-3}' in text)
    check("the re-issue only fires after an intent has gone out",
          '[ "${started:-no}" = yes ]' in loop)
    check("it prints a distinct via= so the record shows which trigger fired",
          "via=activity-absent" in loop)
    check("it prints the reason with the fallback and count state",
          "reason=no real Settings surface in the dump" in loop and "fallback_home=" in loop and "settings_windows=" in loop)
    check("it carries the am output like the other AM lines", "/system/bin/am start -a android.settings.DEVICE_INFO_SETTINGS" in loop)
    check("it cannot fire more often than the bound",
          'reissues=$((reissues + 1))' in loop and '[ "${reissues:-0}" -lt "${REISSUE_MAX:-3}" ]' in loop)
    check("the existing triggers are untouched",
          "via=bootanim-stopped" in text and "via=ss-return" in text)

    print(f"{fails} failing")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
