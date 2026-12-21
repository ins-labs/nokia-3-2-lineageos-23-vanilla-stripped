#!/usr/bin/env python3
"""The frame gate has to accept a real dark page and reject a blank one, and it must not decide on
byte size: run 50792793873 attempt 5 had the Settings activity resumed and 18038 bytes, and the
20000-byte floor threw it away while a blank surface on the same image is about 7 KB.

Cases are driven through the real win_frame_gate out of scripts/lib.sh and the real
scripts/check-frame.py verdict, on the four captures this decision was calibrated on.
"""
import os, pathlib, shutil, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
LIB = ROOT / "scripts/lib.sh"
FIX = pathlib.Path(__file__).resolve().parent / "fixtures"
OLD_FLOOR = 20000


def extract_function(name):
    text = LIB.read_text()
    start = text.index(f"{name}() {{")
    end = text.index("\n}\n", start) + 3
    return text[start:end]


def extract_gate():
    # win_frame_gate calls frame_check, which resolves the checker once (lib.sh) - so the gate
    # cannot be lifted out of lib.sh on its own any more. Both come along, with the real checker
    # path and interpreter, which is also what makes these four fixtures a test of the real
    # scripts/check-frame.py rather than of a copy of its rules.
    return "FRAME_CHECK_PY=%r\nPYTHON_BIN=%r\n" % (str(ROOT / "scripts/check-frame.py"), sys.executable) \
        + extract_function("frame_check") + extract_function("win_frame_gate")


def gate(png, nbytes, resumed, min_bytes=None):
    tmp = pathlib.Path(tempfile.mkdtemp())
    try:
        (tmp / "gate.sh").write_text(extract_gate())
        env = dict(os.environ)
        if min_bytes is not None:
            env["WIN_MIN_PNG_BYTES"] = str(min_bytes)
        cmd = '. "$1"; win_frame_gate "$2" "$3" "$4"; echo " rc=$?"'
        out = subprocess.run(["bash", "-c", cmd, "bash", str(tmp / "gate.sh"), str(png), str(nbytes), resumed],
                             capture_output=True, text=True, env=env, cwd=ROOT)
        return out.stdout.strip()
    finally:
        shutil.rmtree(tmp)


def main():
    fails = 0
    cases = [
        # name, fixture, reported bytes, resumed, want rc, want reason fragment
        ("drawn page, real size", "clean-page-f.png", None, "yes", 0, "clean-page"),
        ("drawn page at attempt-5 size 18038", "clean-page-f.png", 18038, "yes", 0, "clean-page"),
        ("page under a dialog", "dialog-over-page.png", None, "yes", 1, "dialog-over-page"),
        ("blank frame", "anr-no-page.png", None, "yes", 1, "no-page"),
        ("FallbackHome frame (page, not resumed)", "clean-page-h.png", None, "no", 1, "settings-not-resumed"),
        ("truncated file under the crash guard", "clean-page-f.png", 4000, "yes", 1, "crash-guard"),
    ]
    for name, fx, nbytes, resumed, want_rc, want_reason in cases:
        png = FIX / fx
        size = nbytes if nbytes is not None else png.stat().st_size
        out = gate(png, size, resumed)
        rc = out.rsplit("rc=", 1)[-1].strip()
        ok = rc == str(want_rc) and want_reason in out
        print(("PASS " if ok else "FAIL ") + f"{name}: {out}")
        fails += 0 if ok else 1

    # The defect itself: the old floor rejects the attempt-5-class frame without looking at it.
    attempt5 = FIX / "clean-page-f.png"
    old_rejects = 18038 < OLD_FLOOR
    new_accepts = gate(attempt5, 18038, "yes").rsplit("rc=", 1)[-1].strip() == "0"
    print(("PASS " if new_accepts else "FAIL ") + f"old floor at {OLD_FLOOR} would reject a 18038-byte frame: {old_rejects}; new gate accepts it: {new_accepts}")
    fails += 0 if new_accepts else 1

    print(f"{len(cases) + 1 - fails}/{len(cases) + 1} cases pass")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
