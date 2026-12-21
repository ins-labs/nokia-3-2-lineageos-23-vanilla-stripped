#!/usr/bin/env python3
"""The window line has to survive the three things that broke it: a truncated list, an image where
`dumpsys window windows` prints nothing, and a count taken from a different source than the list
beside it. This checks all three by running the real functions out of
scripts/harness-vendor/harness-win.sh against canned dumpsys output.

Why the line exists: the list beside the count used to be `head -6`, so "no Settings window in the
list" was not "no Settings window" (run 50758454986 printed six chrome and dialog titles on
seventeen attempts while its own SurfaceFlinger dump named the Settings activity). Run 50782473606
then printed settings=12/26/25/0 with via flipping from windows to visible-apps on the last of them:
two instruments in one series, not a window count moving. So the dump is now taken once per
attempt, the list, the count and the window tests all read that one dump, every line carries
via=<source>, and a source that answered nothing says so instead of printing 0.
"""
import os, pathlib, shutil, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/harness-vendor/harness-win.sh"


def extract_function(text, name):
    start = text.index(f"{name}() {{")
    end = text.index("\n}\n", start) + 3
    return text[start:end]


def run_functions(windows_dump, visible_dump):
    tmp = pathlib.Path(tempfile.mkdtemp())
    try:
        funcs = "".join(extract_function(SCRIPT.read_text(), n)
                        for n in ("window_dump", "settings_window_count", "window_titles"))
        (tmp / "func.sh").write_text(funcs)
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
                   DUMPSYS_VISIBLE=str(tmp / "visible.txt"),
                   TMPWINERR=str(tmp / "winerr.txt"))
        cmd = ('. "$1"; window_dump; rc=$?; printf "rc=%s\\n" "$rc"; '
               'printf "via=%s\\n" "$WIN_SOURCE"; '
               'printf "count=%s\\n" "$(printf "%s\\n" "$WIN_DUMP" | settings_window_count "$WIN_SOURCE")"; '
               'printf "titles=%s\\n" "$(printf "%s\\n" "$WIN_DUMP" | window_titles)"')
        out = subprocess.run(["sh", "-c", cmd, "sh", str(tmp / "func.sh")],
                             capture_output=True, text=True, env=env)
        fields = {}
        for line in out.stdout.splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                fields[k] = v
        return fields
    finally:
        shutil.rmtree(tmp)


def main():
    failures = []
    text = SCRIPT.read_text()

    for needle, why in [
        ("HARNESS-WIN-WINDOW-TRY attempt=$attempt via=$WIN_SOURCE", "the attempt line does not say which source it read"),
        ("HARNESS-WIN-WINDOWS-COUNT attempt=$attempt settings=$wc_n", "the count line is missing"),
        ("via=$WIN_SOURCE\"", "the count line does not carry the source"),
        ("source-failed", "a failed source is not named as failed"),
        ("windows=[${titles:-none}]", "the list line is missing"),
    ]:
        if needle not in text:
            failures.append(why)

    loop = text.find('while [ "$attempt" -lt 18 ]')
    dump_calls = text.count("window_dump || true")
    if loop < 0:
        failures.append("the attempt loop is gone")
    if dump_calls != 1:
        failures.append(f"the attempt loop takes {dump_calls} dumps, it must take exactly one")
    if text.find("window_dump || true") < loop:
        failures.append("the dump is not taken inside the attempt loop")
    titles_fn = extract_function(text, "window_titles")
    if "| head" in titles_fn or "head -" in titles_fn:
        failures.append("window_titles truncates the list again; a truncated list is not an absence")

    two_settings = ("Window{1 u0 com.android.settings/.Settings}\n"
                    "Window{2 u0 com.android.settings/.Settings$MyDeviceInfoActivity}\n")
    cases = [
        ("windows dump answers with two Settings windows", two_settings, "",
         {"rc": "0", "via": "windows", "count": "2"}),
        ("windows dump empty, visible-apps answers", "",
         "com.android.settings/.Settings\ncom.android.settings/.Settings\ncom.android.settings/.Settings\n",
         {"rc": "0", "via": "visible-apps", "count": "3"}),
        ("both forms print nothing", "", "",
         {"rc": "1", "via": "unavailable", "count": "source-failed"}),
    ]
    passed = 0
    for name, windows_dump, visible_dump, want in cases:
        got = run_functions(windows_dump, visible_dump)
        ok = all(got.get(k) == v for k, v in want.items())
        print(("PASS " if ok else "FAIL ") + f"{name}: got={got} want={want}")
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
