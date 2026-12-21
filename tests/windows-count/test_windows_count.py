#!/usr/bin/env python3
"""The window count line has to survive the two things that broke the window list: truncation and
an image where `dumpsys window windows` prints nothing. This checks both, by running the real
function out of scripts/harness-vendor/harness-win.sh against canned dumpsys output.

Why the line exists: the list beside it is `head -6`, so "no Settings window in the list" is not
"no Settings window". Run 50758454986 printed six chrome and dialog titles on seventeen attempts
while its own SurfaceFlinger dump named com.android.settings/.Settings$MyDeviceInfoActivity.
"""
import os, pathlib, shutil, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/harness-vendor/harness-win.sh"


def extract_function(text):
    start = text.index("settings_window_count() {")
    end = text.index("\n}\n", start) + 3
    return text[start:end]


def run_count(windows_dump, visible_dump):
    tmp = pathlib.Path(tempfile.mkdtemp())
    try:
        (tmp / "func.sh").write_text(extract_function(SCRIPT.read_text()))
        (tmp / "windows.txt").write_text(windows_dump)
        (tmp / "visible.txt").write_text(visible_dump)
        bindir = tmp / "bin"
        bindir.mkdir()
        shim = bindir / "dumpsys"
        shim.write_text(
            "#!/bin/sh\n"
            'case "$*" in\n'
            '  "window windows") cat "$DUMPSYS_WINDOWS" ;;\n'
            '  "window visible-apps") cat "$DUMPSYS_VISIBLE" ;;\n'
            "esac\n"
        )
        shim.chmod(0o755)
        env = dict(os.environ, PATH=bindir.as_posix() + ":" + os.environ["PATH"],
                   DUMPSYS_WINDOWS=str(tmp / "windows.txt"),
                   DUMPSYS_VISIBLE=str(tmp / "visible.txt"))
        out = subprocess.run(["sh", "-c", '. "$1"; settings_window_count', "sh", str(tmp / "func.sh")],
                             capture_output=True, text=True, env=env)
        return out.stdout.strip()
    finally:
        shutil.rmtree(tmp)


def main():
    failures = []
    text = SCRIPT.read_text()

    if "HARNESS-WIN-WINDOWS-COUNT attempt=$attempt settings=" not in text:
        failures.append("the count line is missing from harness-win.sh")
    if "head -6" not in text:
        failures.append("the head -6 window list this guards is gone; revisit the reason for the line")
    loop = text.find('while [ "$attempt" -lt 18 ]')
    line = text.find("HARNESS-WIN-WINDOWS-COUNT")
    if loop < 0 or line < loop:
        failures.append("the count line is not inside the window attempt loop")

    cases = [
        ("two Settings windows in the dump",
         "Window{1 u0 com.android.settings/.Settings}\nWindow{2 u0 com.android.settings/.Settings$MyDeviceInfoActivity}\n",
         "", "2 windows"),
        ("dump answers with no Settings window", "Window{1 u0 com.android.systemui/.SystemUI}\n", "", "0 windows"),
        ("dump prints nothing, fallback answers", "",
         "com.android.settings/.Settings\ncom.android.settings/.Settings\ncom.android.settings/.Settings\n",
         "3 visible-apps"),
    ]
    passed = 0
    for name, windows_dump, visible_dump, want in cases:
        got = run_count(windows_dump, visible_dump)
        ok = got == want
        print(("PASS " if ok else "FAIL ") + f"{name}: got={got!r} want={want!r}")
        if ok:
            passed += 1
        else:
            failures.append(name)

    for f in failures:
        print(f"FAIL {f}")
    print(f"{passed}/{len(cases)} cases pass")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
