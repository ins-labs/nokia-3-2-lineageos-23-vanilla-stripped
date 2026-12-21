#!/usr/bin/env python3
"""The pixel gate has to be able to run. It never did.

run-pass.sh:8 does `cd "$(dirname "$0")"`, so the pass's cwd is scripts/, and
scripts/lib.sh:587 and :691 called `/usr/bin/python3 ./scripts/check-frame.py`: that resolves to
scripts/scripts/check-frame.py, which does not exist. Python exits 2 with "can't open file" on
stderr, the caller kept only the checker's `verdict=` line, found none, and printed a bare
`frame_exit=2` with no reason. Two is also check-frame.py's own "no page" code, so a checker that
never ran was indistinguishable from a page that was not drawn - in every lane.

This sources the real lib.sh from the cwd the pass actually has (scripts/) and calls the real
frame_check and win_frame_gate. A test that only grepped lib.sh for the string would have passed
on the broken version.
"""
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
FIX = ROOT / "tests/frame-gate/fixtures"
OLD_LITERAL = "./scripts/check-frame.py"   # what lib.sh used to run, from cwd=scripts/


def run(script):
    """Source the real lib.sh with cwd=scripts/ - the cwd the pass runs with - and run script."""
    tmp = pathlib.Path(tempfile.mkdtemp())
    try:
        env = dict(os.environ, ROM_WORK=str(tmp / "romtest"), PYTHON_BIN=sys.executable)
        out = subprocess.run(["bash", "-c", script], cwd=SCRIPTS, capture_output=True,
                             text=True, env=env)
        return out.stdout.strip(), out.stderr.strip(), out.returncode
    finally:
        shutil.rmtree(tmp)


def status(out):
    """The last rc=<n> the script printed (frame_check prints without a trailing newline)."""
    tail = out.rsplit("rc=", 1)[-1].split()[0] if "rc=" in out else "missing"
    return tail


def main():
    fails = 0
    total = 0

    def check(name, ok, detail):
        nonlocal fails, total
        total += 1
        print(("PASS " if ok else "FAIL ") + f"{name}: {detail}")
        fails += 0 if ok else 1

    # 1. The defect, as a fact about the cwd the pass has: the old literal is nowhere.
    check("old literal does not resolve from the pass's cwd",
          not (SCRIPTS / OLD_LITERAL).exists(),
          f"cwd={SCRIPTS} path={OLD_LITERAL} exists={(SCRIPTS / OLD_LITERAL).exists()}")

    # 2. The resolution: one path, from lib.sh's own directory, and it exists.
    out, err, rc = run('. ./lib.sh; printf "resolved=%s\n" "$FRAME_CHECK_PY"; '
                       'if [ -f "$FRAME_CHECK_PY" ]; then echo present=yes; else echo present=no; fi')
    resolved = [l.split("=", 1)[1] for l in out.splitlines() if l.startswith("resolved=")]
    present = [l.split("=", 1)[1] for l in out.splitlines() if l.startswith("present=")]
    check("frame checker resolved and present",
          rc == 0 and present == ["yes"] and bool(resolved)
          and pathlib.Path(resolved[0]) == SCRIPTS / "check-frame.py",
          f"resolved={resolved} present={present} rc={rc} err={err[-160:]!r}")

    # 3. frame_check returns the checker's own verdict, from the real cwd.
    for fx, want_rc, want_reason in [("clean-page-f.png", 0, "clean-page"),
                                     ("dialog-over-page.png", 1, "dialog-over-page"),
                                     ("anr-no-page.png", 2, "no-page")]:
        out, err, rc = run(f'. ./lib.sh; rc=0; frame_check "{FIX / fx}" || rc=$?; echo; echo "rc=$rc"')
        check(f"frame_check {fx}", status(out) == str(want_rc) and want_reason in out,
              f"rc={status(out)} want={want_rc} reason_present={want_reason in out}")

    # 4. A checker that is not there is not "no page": its own code and its own words.
    out, err, rc = run('. ./lib.sh; FRAME_CHECK_PY=/nonexistent/check-frame.py; '
                       'rc=0; frame_check /tmp/x.png || rc=$?; echo; echo "rc=$rc"')
    check("missing checker has its own code, not 2",
          status(out) == "4" and "frame-check-missing" in out,
          f"rc={status(out)} out={out!r}")

    # 5. A checker that runs but prints no verdict is not "no page" either.
    out, err, rc = run('. ./lib.sh; d=$(mktemp -d); : > "$d/check-frame.py"; '
                       'FRAME_CHECK_PY="$d/check-frame.py"; rc=0; frame_check /tmp/x.png || rc=$?; '
                       'echo; echo "rc=$rc"')
    check("checker with no verdict line is named",
          status(out) == "5" and "frame-check-no-verdict" in out,
          f"rc={status(out)} out={out!r}")

    # 6. win_frame_gate, the real gate, now carries a verdict and a zero exit.
    png = FIX / "clean-page-f.png"
    out, err, rc = run(f'. ./lib.sh; rc=0; win_frame_gate "{png}" {png.stat().st_size} yes '
                       '|| rc=$?; echo; echo "rc=$rc"')
    check("win_frame_gate passes a drawn page",
          status(out) == "0" and "verdict=pass" in out and "frame_exit=0" in out,
          f"rc={status(out)} out={out!r}")

    # 7. The gate still names its other rejections, and a missing checker is not one of them.
    out, err, rc = run(f'. ./lib.sh; rc=0; win_frame_gate "{png}" 100 yes || rc=$?; echo; echo "rc=$rc"')
    check("crash guard still says crash-guard", status(out) == "1" and "crash-guard" in out,
          f"rc={status(out)} out={out!r}")

    out, err, rc = run(f'. ./lib.sh; FRAME_CHECK_PY=/nonexistent/check-frame.py; '
                       f'rc=0; win_frame_gate "{png}" {png.stat().st_size} yes || rc=$?; '
                       'echo; echo "rc=$rc"')
    check("gate names a missing checker instead of grading",
          status(out) == "1" and "frame-check-missing" in out and "frame_exit=4" in out,
          f"rc={status(out)} out={out!r}")

    print(f"{total - fails}/{total} cases pass")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
