#!/usr/bin/env python3
"""A Settings-owned window is not a drawn Settings page, and the rejection has to say what it saw.

harness-win.sh kept a capture whenever a Settings-owned window existed and printed the resumed
activity as `before=[]` / `after=[]` when dumpsys answered nothing. Run 50827258708 resumed nothing
(`before=[]`, `after=[]`), found
com.android.settings/com.android.settings.homepage.DeepLinkHomepageActivity, and with
system_server restarts=3 nothing was drawing Settings, so screencap returned the launcher
wallpaper - 351246 bytes of it, which the host then graded.

Two things are checked here, through the real functions out of harness-win.sh against canned
dumpsys output:
  * only a Settings activity that is not FallbackHome or a homepage. placeholder counts as the
    resumed page, and the guest's own resumed_settings token uses that same matcher (the case
    pattern it replaces accepted only the shorthand com.android.settings/.Settings$... form);
  * a rejected attempt carries the raw resumed line and the word `none` beside the marker, so a
    reader can tell "never resumed" from "resumed and not drawn".
"""
import os
import pathlib
import shutil
import subprocess
import tempfile
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/harness-vendor/harness-win.sh"
FUNCS = ("focus_raw", "resumed_activity", "settings_resumed", "not_resumed_line")

DEVICE_INFO_SHORT = ("topResumedActivity=ActivityRecord{2f1c3d4 u0 "
                     "com.android.settings/.Settings$DeviceInfoActivity t42}")
DEVICE_INFO_FULL = ("topResumedActivity=ActivityRecord{2f1c3d4 u0 com.android.settings/"
                    "com.android.settings.Settings$DeviceInfoActivity t42}")
DEEPLINK_HOME = ("topResumedActivity=ActivityRecord{99aa u0 com.android.settings/"
                 "com.android.settings.homepage.DeepLinkHomepageActivity t7}")
FALLBACK_HOME = ("mResumedActivity: ActivityRecord{5b5b u0 "
                 "com.android.settings/.FallbackHome t3}")
FOCUS = ("  mCurrentFocus=Window{4c1d u0 com.android.settings/"
         "com.android.settings.homepage.DeepLinkHomepageActivity}")


def extract(name):
    text = SCRIPT.read_text()
    start = text.index(f"{name}() {{")
    end = text.index("\n}\n", start) + 3
    return text[start:end]


def run(body, activity="", window=""):
    tmp = pathlib.Path(tempfile.mkdtemp())
    try:
        (tmp / "funcs.sh").write_text("\n".join(extract(n) for n in FUNCS))
        (tmp / "activity.txt").write_text(activity)
        (tmp / "window.txt").write_text(window)
        shim = tmp / "dumpsys"
        shim.write_text('#!/bin/sh\ncase "$*" in\n'
                        '  "activity activities") cat "$CANNED_ACTIVITY" ;;\n'
                        '  window) cat "$CANNED_WINDOW" ;;\n'
                        'esac\n')
        shim.chmod(0o755)
        env = dict(os.environ, DUMPSYS_BIN=str(shim),
                   CANNED_ACTIVITY=str(tmp / "activity.txt"),
                   CANNED_WINDOW=str(tmp / "window.txt"))
        # $1 = the functions file, $2 = the resumed-activity line the body is given.
        proc = subprocess.run(["sh", "-c", '. "$1"; shift; %s' % body, "sh",
                               str(tmp / "funcs.sh"), activity],
                              capture_output=True, text=True, env=env)
        return proc.stdout.strip(), proc.stderr.strip()
    finally:
        shutil.rmtree(tmp)


def main():
    fails = 0
    total = 0

    def check(name, ok, detail):
        nonlocal fails, total
        total += 1
        print(("PASS " if ok else "FAIL ") + f"{name}: {detail}")
        fails += 0 if ok else 1

    for label, line, want in [
            ("device-info, shorthand component", DEVICE_INFO_SHORT, "0"),
            ("device-info, fully qualified component", DEVICE_INFO_FULL, "0"),
            ("Settings home screen (the wallpaper case)", DEEPLINK_HOME, "1"),
            ("FallbackHome placeholder", FALLBACK_HOME, "1"),
            ("nothing resumed", "", "1")]:
        out, err = run('rc=0; settings_resumed "$1" || rc=$?; echo "rc=$rc"', line)
        check(f"settings_resumed rejects nothing but the page: {label}",
              out.endswith(f"rc={want}"), f"rc_line={out!r} err={err[-120:]!r}")

    # The raw line and the word none: the marker is what a reader gets when the page did not come.
    out, err = run('not_resumed_line 2 "$1" before', DEEPLINK_HOME, FOCUS)
    check("a rejected attempt carries the raw resumed line",
          "topResumedActivity" in out and "DeepLinkHomepageActivity" in out,
          f"line={out!r}")

    out, err = run('not_resumed_line 2 "$1" before', "", "")
    check("an empty resumed activity prints none, not []",
          "before=[none]" in out and "focus=[none]" in out,
          f"line={out!r}")

    out, err = run('not_resumed_line 2 "$1" after', "", FOCUS)
    check("the after-marker carries the focused window",
          "after=[none]" in out and "mCurrentFocus" in out,
          f"line={out!r}")

    # resumed_activity still prefers the top-resumed line, now through the one dumpsys entry point.
    out, err = run('resumed_activity', DEVICE_INFO_FULL + "\n" + FALLBACK_HOME, "")
    check("resumed_activity prefers topResumedActivity", "DeviceInfoActivity" in out,
          f"line={out!r}")

    print(f"{total - fails}/{total} cases pass")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
