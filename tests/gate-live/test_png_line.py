#!/usr/bin/env python3
"""The capture line must describe the picture, not the window loop's stored verdict.

Run 50732050975 printed `HARNESS-WIN-PNG bytes=47337 ... window_state=missing component=none`
beside a real 47337-byte frame, because `window_state` on that line was the window loop's last
verdict rather than anything measured about the capture. A reader cannot tell from that line
whether the frame was taken while the gate had given up or after it had passed.

The line now carries the verdict as a labelled reference: which attempt decided it, what it
decided, and at what guest uptime. This test extracts the formatter from the guest script and
runs it, so it exercises the code that builds the line rather than a copy of it.

Run: python3 tests/gate-live/test_png_line.py
"""
import pathlib
import re
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "harness-vendor" / "harness-win.sh"


def extract(name):
    text = SCRIPT.read_text()
    m = re.search(rf"^{name}\(\) \{{.*?^\}}", text, re.S | re.M)
    if not m:
        raise SystemExit(f"{name}() not found in {SCRIPT}")
    return m.group(0)


def render(*args):
    with tempfile.NamedTemporaryFile("w", suffix=".sh", delete=False) as fh:
        fh.write(extract("png_line") + "\n")
        fh.write("png_line " + " ".join(f'"{a}"' for a in args) + "\n")
        path = fh.name
    out = subprocess.run(["bash", path], capture_output=True, text=True)
    return out.stdout.strip(), out.stderr.strip()


results = []


def record(name, ok, detail):
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'} {name}: {detail}")


def test_labelled_verdict():
    line, err = render("47337", "1280", "800", "8cc5e0b3", "", "stopped", "1264", "18", "missing", "949", "none")
    ok = (not err
          and "window_verdict_attempt=18" in line
          and "window_verdict_state=missing" in line
          and "window_verdict_uptime=949" in line
          and "bytes=47337" in line and "hash=8cc5e0b3" in line)
    record("capture-line-labels-the-verdict-with-attempt-and-time", ok, line[:160] or err[:160])


def test_no_bare_window_state():
    line, _ = render("47337", "1280", "800", "abc", "", "stopped", "1264", "18", "missing", "949", "none")
    ok = not re.search(r"(?<!_)window_state=", line)
    record("capture-line-carries-no-bare-window_state", ok, line[:160])


def test_no_attempt_run():
    line, _ = render("42072", "1280", "800", "def", "10", "stopped", "766", "", "", "", "")
    ok = ("window_verdict_attempt=none" in line
          and "window_verdict_state=unknown" in line
          and "window_verdict_uptime=never" in line)
    record("capture-line-says-none-when-no-attempt-ran", ok, line[:160])


def test_script_has_no_bare_window_state_on_the_capture_line():
    """The regression itself, read straight off the script: the capture line must not carry the
    loop's verdict under the field name a reader would take as a description of the frame."""
    text = SCRIPT.read_text()
    bad = [ln for ln in text.splitlines()
           if "HARNESS-WIN-PNG" in ln and re.search(r"(?<!_)window_state=", ln)]
    record("script-capture-line-has-no-bare-window_state", not bad, bad[0][:140] if bad else "none")


def main():
    test_script_has_no_bare_window_state_on_the_capture_line()
    test_labelled_verdict()
    test_no_bare_window_state()
    test_no_attempt_run()
    print(f"\n{sum(results)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
