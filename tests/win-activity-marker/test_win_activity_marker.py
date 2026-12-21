#!/usr/bin/env python3
"""The capture's activity markers must never print empty, and must not cut a record in half.

Why this exists: run 50827258708 captured a frame and printed

  HARNESS-WIN-SETTINGS-ACTIVITY            <- nothing after the marker
  HARNESS-WIN-SIZE attempt=1 bytes=351246 resumed_settings=no

so the log cannot say which activity was in front of the camera, and the frame was filed as
"not Settings" on the strength of an empty field. resumed_activity() piped

  timeout 6 dumpsys activity activities | awk ... | tr -d '\r' | cut -c1-200

and that shape has two ways to lose the answer: when timeout kills dumpsys mid-stream awk prints
nothing at all, and the 200-character cut lands inside a resumed-activity record and drops the
component. Run 50810873822 shows the second one on the neighbouring marker: HARNESS-WIN-ACTIVITY
was 421 characters on the console with 400 carried, cut mid-record.

resumed_activity() now writes dumpsys to a file and parses the file, retries once, falls back to
mResumedActivity and then to dumpsys window's mCurrentFocus, and prints the whole line. The marker
carries resumed=[...] owning=[...] src=..., and when every source is empty it prints
HARNESS-WIN-SETTINGS-ACTIVITY-EMPTY with a reason instead of an empty field.
"""
import pathlib, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "harness-vendor" / "harness-win.sh"

TOP = ("  mResumedActivity: ActivityRecord{4a1b2c3 u0 com.android.settings/.Settings$"
       "MyDeviceInfoActivity t42}\n")
TOP_LONG = ("  topResumedActivity=ActivityRecord{9f8e7d6 u0 com.android.settings/"
            ".Settings$MyDeviceInfoActivity t42 f} with a trailing note that runs well past the "
            "two hundred character cut the old parser used and names the owning task as well\n")


def extract_function(text, name):
    start = text.index(f"{name}() {{")
    end = text.index("\n  }\n", start) + 4
    return text[start:end]


def run_parser(func_name, dump_text):
    tmp = pathlib.Path(tempfile.mkdtemp())
    dump = tmp / "dumpsys.txt"
    dump.write_text(dump_text)
    script = tmp / "func.sh"
    script.write_text(extract_function(SCRIPT.read_text(), func_name) + f'\n{func_name} "$1"\n')
    out = subprocess.run(["sh", str(script), str(dump)], capture_output=True, text=True)
    return out.returncode, out.stdout.strip()


def main():
    text = SCRIPT.read_text()
    fails = 0

    def check(name, ok, detail=""):
        nonlocal fails
        print(("PASS " if ok else "FAIL ") + name + (f": {detail}" if detail else ""))
        if not ok:
            fails += 1

    rc, out = run_parser("parse_resumed", TOP_LONG)
    want = TOP_LONG.strip()
    check("a long topResumedActivity line comes back whole", rc == 0 and out == want,
          f"len={len(out)} want={len(want)}")
    check("it is not truncated at 200 characters", len(out) > 200, str(len(out)))

    rc, out = run_parser("parse_resumed", TOP)
    check("mResumedActivity is not taken for topResumedActivity", out == "", repr(out[:80]))

    rc, out = run_parser("parse_resumed_other", TOP)
    check("mResumedActivity is the fallback and comes back whole", out == TOP.strip(), repr(out[:80]))

    check("an empty marker has its own line", "HARNESS-WIN-SETTINGS-ACTIVITY-EMPTY" in text)
    check("the marker carries the resumed activity in full", "resumed=[$activity_after]" in text)
    check("the marker carries the owning activity", "owning=[$owning_after]" in text)
    check("the marker names which source answered", "src=${ACTIVITY_SRC:-none}" in text)
    check("no 200-character cut survives in the script", "cut -c1-200" not in text)
    marker_lines = [l for l in text.splitlines() if "HARNESS-WIN-ACTIVITY " in l]
    check("no character cut survives on the ACTIVITY marker",
          marker_lines and all("cut -c" not in l for l in marker_lines),
          "|".join(marker_lines)[:200])
    check("resumed_activity parses a file rather than a pipe",
          'timeout 15 /system/bin/dumpsys activity activities > "$ACTIVITY_DUMP"' in text)
    check("the ACTIVITY marker is bounded by lines, not characters",
          'while IFS= read -r a_line; do say "HARNESS-WIN-ACTIVITY $a_line"; done' in text)

    print(f"{fails} failing")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
