#!/usr/bin/env python3
"""The four evidence lines exist; the artifact has to prove it, not assume it.

What is already on main and what this pins:
  - HARNESS-WIN-FOCUS and HARNESS-WIN-ANR are printed per attempt by
    scripts/harness-vendor/evidence-lines.sh and wired at harness-win.sh:267-268.
  - HARNESS-LOGCAT-BEAT is printed per attempt from the guest's own logcat file.
  - HARNESS-WIN-FRAME had two producers and neither was complete: the guest printed bytes and
    sha256 with verdict=unknown (the image has no PNG decoder), and the host printed a verdict
    with no hash and no statement of which side judged it. Run 50871278620's artifact carried the
    host line, so a frame in a report could not be tied to the bytes anyone opened.

These checks pin the three things this branch adds: one host frame line carrying bytes, sha256,
verdict and source=host; a single evidence-paths line naming all four pieces of evidence and
whether each is present; and a pull of the guest's own logcat so the artifact carries the guest's
copy as well as the host's stream.
"""
import hashlib
import pathlib
import re
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
LIB = ROOT / "scripts" / "lib.sh"
RUNPASS = ROOT / "scripts" / "run-pass.sh"
WORKFLOW = ROOT / ".github" / "workflows" / "harness.yml"

PASSES, FAILS = [], []


def check(name, cond, detail=""):
    if cond:
        PASSES.append(name)
        print(f"PASS {name}")
    else:
        FAILS.append(f"{name}: {detail}")
        print(f"FAIL {name}: {detail}")


def funcs_text():
    text = LIB.read_text()
    out = []
    for name in ("win_frame_line", "evidence_ref_state", "win_evidence_paths", "pull_guest_logcat"):
        m = re.search(rf"^{name}\(\) \{{.*?\n\}}\n", text, re.S | re.M)
        if not m:
            return None, name
        out.append(m.group(0))
    return "\n".join(out), None


def run_sh(script_body):
    tmp = pathlib.Path(tempfile.mkdtemp())
    f = tmp / "t.sh"
    f.write_text("set -uo pipefail\n" + script_body)
    r = subprocess.run(["bash", str(f)], capture_output=True, text=True, timeout=60)
    return r.stdout.strip(), r.returncode


def main():
    text, missing = funcs_text()
    check("lib.sh defines the three evidence helpers", text is not None, f"missing {missing}")

    if text is not None:
        tmp = pathlib.Path(tempfile.mkdtemp())
        png = tmp / "frame.png"
        png.write_bytes(b"\x89PNG\r\n\x1a\n" + b"x" * 500)
        digest = hashlib.sha256(png.read_bytes()).hexdigest()

        out, _ = run_sh(text + f'\nwin_frame_line "{png}" 3 "verdict=page frame_exit=0"\n')
        check("host frame line carries bytes", "bytes=508" in out, out)
        check("host frame line carries the file's sha256", digest in out, out)
        check("host frame line says source=host", "source=host" in out, out)
        check("host frame line keeps the verdict", "verdict=page" in out, out)

        out, _ = run_sh(text + f'\nwin_frame_line "{tmp}/absent.png" 4 "reject reason=crash-guard"\n')
        check("host frame line on a missing file says bytes=0 sha256=none",
              "bytes=0" in out and "sha256=none" in out, out)

        serial = tmp / "serial.log"
        serial.write_text("HARNESS-WIN-FOCUS attempt=3 resumed=Settings focus=Settings\n")
        out, _ = run_sh(text + f'\nevidence_ref_state "{tmp}" "serial.log#HARNESS-WIN-FOCUS"\n')
        check("a line reference resolves PRESENT", out.startswith("PRESENT"), out)
        out, _ = run_sh(text + f'\nevidence_ref_state "{tmp}" "serial.log#HARNESS-WIN-ANR"\n')
        check("a missing line reference resolves ABSENT", out.startswith("ABSENT"), out)
        out, _ = run_sh(text + f'\nevidence_ref_state "{tmp}" "hostshare/guest-settings.png"\n')
        check("a missing file resolves ABSENT", out.startswith("ABSENT"), out)

        (tmp / "hostshare").mkdir()
        (tmp / "hostshare" / "guest-settings.png").write_bytes(b"x" * 42)
        out, _ = run_sh(text + f'\nwin_evidence_paths "{tmp}"\n')
        check("evidence-paths counts what is present", "present=2/5" in out, out)
        check("evidence-paths names every path", all(k in out for k in
              ("focus=serial.log#HARNESS-WIN-FOCUS", "frame=hostshare/guest-settings.png",
               "anr=serial.log#HARNESS-WIN-ANR", "logcat-host=logcat-image.txt",
               "logcat-guest=guest-logcat")), out)

        empty = pathlib.Path(tempfile.mkdtemp())
        out, _ = run_sh(text + f'\nwin_evidence_paths "{empty}"\n')
        check("evidence-paths on an empty dir reports 0/5", "present=0/5" in out, out)

    libtext = LIB.read_text()
    check("lib.sh no longer prints a hashless frame line",
          "printf 'HARNESS-WIN-FRAME attempt=%s bytes=%s %s" not in libtext,
          "the old format string is still in lib.sh")
    check("lib.sh prints the frame line through win_frame_line",
          libtext.count('printf \'HARNESS-WIN-FRAME %s\\n\' "$(win_frame_line') == 2,
          "expected two call sites")

    rptext = RUNPASS.read_text()
    check("run-pass.sh pulls the guest logcat", "pull_guest_logcat \"$OUT\"" in rptext,
          "no pull_guest_logcat call")
    check("run-pass.sh prints evidence-paths into the pass output",
          'milestone "$OUT" evidence-paths' in rptext, "no evidence-paths milestone")
    check("win-evidence.txt carries the evidence-paths line",
          'echo "$(win_evidence_paths "$out")"' in rptext, "win_evidence does not write it")

    check("the artifact list carries the guest logcat directory",
          "out-${{ matrix.variant }}/guest-logcat/" in WORKFLOW.read_text(),
          "guest-logcat/ is not in the pass artifact list")

    for f in ("scripts/lib.sh", "scripts/run-pass.sh"):
        r = subprocess.run(["bash", "-n", str(ROOT / f)], capture_output=True, text=True)
        check(f"bash -n clean: {f}", r.returncode == 0, r.stderr.strip()[:200])

    print(f"\nsummary checks={len(PASSES) + len(FAILS)} pass={len(PASSES)} fail={len(FAILS)}")
    for f in FAILS:
        print(f"  FAIL: {f}")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
