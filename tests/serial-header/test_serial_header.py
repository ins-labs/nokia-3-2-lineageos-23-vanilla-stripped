#!/usr/bin/env python3
"""The serial log names its own run.

Why this exists: run 50886316042's serial.log is 530467 bytes and contains the string
"50886316042" zero times. The suite's run-id-match check therefore FAILed on a real, complete
log, and so did the same check on run 50874966174 the night before. That is not a grading
problem, it is the emitter's: a log that cannot say which run produced it makes every claim
drawn from it a claim about *a* log rather than about that run.

QEMU opens the file itself (-serial file:$out/serial.log), so the header is appended once the
file exists rather than written before the launch. This test pins the shape of the line, that
the run id is in it, and that a suite-style membership check passes on the result.
"""
import os, pathlib, re, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
LIB = ROOT / "scripts" / "lib.sh"
VM = ROOT / "scripts" / "vm.sh"
LIB_TEXT = LIB.read_text()
VM_TEXT = VM.read_text()

PASSES, FAILS = [], []


def check(name, cond, detail=""):
    if cond:
        PASSES.append(name)
        print(f"PASS {name}")
    else:
        FAILS.append(f"{name}: {detail}")
        print(f"FAIL {name}: {detail}")


def extract_function(text, name):
    start = text.index(f"{name}() {{")
    end = text.index("\n}\n", start) + 3
    return text[start:end]


def run_header(run_id, variant_dir, sha="deadbeef", pre=""):
    if "serial_header() {" not in LIB_TEXT:
        return "", 1
    fn = extract_function(LIB_TEXT, "serial_header")
    tmp = pathlib.Path(tempfile.mkdtemp())
    out = tmp / variant_dir
    out.mkdir()
    (out / "serial.log").write_text(pre)
    script = tmp / "t.sh"
    script.write_text("#!/bin/bash\nset -uo pipefail\n" + fn + '\nserial_header "$1"\n')
    env = dict(os.environ, GITHUB_RUN_ID=run_id, GITHUB_SHA=sha)
    r = subprocess.run(["bash", str(script), str(out)], capture_output=True, text=True, env=env)
    return (out / "serial.log").read_text(), r.returncode


def main():
    check("lib.sh defines serial_header", "serial_header() {" in LIB_TEXT, "not defined")
    # Ordering, not timing: the header must be written before QEMU is launched, and the serial
    # chardev must append, or QEMU's truncate on open eats the header and line 1 is a race.
    launch = VM_TEXT.index("local qemu=(qemu-system-aarch64") if "local qemu=(qemu-system-aarch64" in VM_TEXT else -1
    call = VM_TEXT.index('serial_header "$out"') if 'serial_header "$out"' in VM_TEXT else -1
    check("vm.sh writes the header before the qemu launch",
          launch != -1 and call != -1 and call < launch,
          f"launch at {launch}, serial_header at {call}: the header is written after the launch")
    check("the serial chardev opens the log with append=on so QEMU cannot truncate the header",
          ",append=on" in VM_TEXT and "-serial chardev:serialconsole" in VM_TEXT
          and "-serial file:" not in VM_TEXT,
          "the serial log is not opened in append mode by QEMU")

    text, rc = run_header("50886316042", "out-control", pre="[    0.000000][    T0] Booting Linux\n")
    check("the header is appended, not written over the log",
          "Booting Linux" in text, f"log was replaced: {text[:120]!r}")
    check("the line names the run",
          "run=50886316042" in text, f"no run= in {text[:160]!r}")
    check("the line names the variant", "variant=out-control" in text, f"no variant in {text[:160]!r}")
    check("the line names the head", "head=deadbeef" in text, f"no head in {text[:160]!r}")
    check("a suite-style membership check passes on the result",
          "50886316042" in text, "the run id is not findable in the log")
    check("the header starts with a comment marker so no parser reads it as a kernel line",
          any(l.startswith("# serial.log run=") for l in text.splitlines()),
          f"no '# serial.log run=' line in {text[:160]!r}")
    check("it returns 0", rc == 0, f"rc={rc}")

    # The real case: the header is written into the file before QEMU opens it, so the file is
    # empty when it lands and the header must be line 1 - not merely present somewhere.
    text0, rc0 = run_header("50886316042", "out-control", pre="")
    check("on the log QEMU will open, the header is line 1",
          text0.splitlines() and text0.splitlines()[0].startswith("# serial.log run="),
          f"line 1 is not the header: {text0[:160]!r}")
    check("line 1 carries the run id",
          text0.splitlines() and "run=50886316042" in text0.splitlines()[0],
          f"line 1 has no run id: {text0[:160]!r}")

    # A log that does not exist yet must not fail the pass.
    tmp = pathlib.Path(tempfile.mkdtemp())
    if "serial_header() {" not in LIB_TEXT:
        check("a missing outdir does not fail the pass", False, "serial_header not defined")
        fn = None
    else:
        fn = extract_function(LIB_TEXT, "serial_header")
    if fn is not None:
        script = tmp / "t.sh"
        script.write_text("#!/bin/bash\nset -uo pipefail\n" + fn + '\nserial_header "$1"\n')
        r = subprocess.run(["bash", str(script), str(tmp / "nope")], capture_output=True, text=True)
        check("a missing outdir does not fail the pass", r.returncode == 0, f"rc={r.returncode} {r.stderr[:120]}")

    check("bash -n clean: scripts/lib.sh",
          subprocess.run(["bash", "-n", str(LIB)], capture_output=True).returncode == 0, "bash -n failed")
    check("bash -n clean: scripts/vm.sh",
          subprocess.run(["bash", "-n", str(VM)], capture_output=True).returncode == 0, "bash -n failed")

    print(f"\nsummary checks={len(PASSES)+len(FAILS)} pass={len(PASSES)} fail={len(FAILS)}")
    if FAILS:
        print("\nFAILURES:")
        for f in FAILS:
            print("  FAIL:", f)
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
