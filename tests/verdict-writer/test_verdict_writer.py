#!/usr/bin/env python3
"""The pass's verdict writer, run on its own: one document, whole, from the pass's own records.

CHK-VERDICT decides a verdict.json that a lane writes; this test proves the writer that produces
it, on the records a pass leaves behind, without booting anything. The function is lifted out of
scripts/run-pass.sh by name, so the test runs the same code the pass runs rather than a copy.

Cases:
  pass       rc=0, a settled lane           -> verdict PASS, phases from phases.txt
  failed     rc=1, a die reason             -> verdict FAIL, reason carried
  hardstop   rc=1, the gate's HARDSTOP line -> verdict LOG_BRANCH_STALLED
  atomic     the temporary file is gone after the write, and the document parses
  unfilled   a lane that recorded no boundary -> phases are null, not invented

usage: python3 tests/verdict-writer/test_verdict_writer.py
exit 0 when every case passes, 1 when one does not.
"""
import json
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
PASS_SH = ROOT / "scripts/run-pass.sh"

PHASES = """# A9 phase boundaries
0.0     vm-start
693.2   boot-completed
2493.2  settle-end
2493.2  pass-end
"""


def extract(name):
    """The function as it stands in run-pass.sh, to its real closing brace.

    The body carries a python heredoc whose dict literals end in a `}` at column zero, so the first
    `\n}\n` is not the function's end: the search starts after the heredoc's own terminator.
    """
    text = PASS_SH.read_text()
    start = text.index(f"{name}() {{")
    marker = text.find("\nVERDICT_PY\n", start)
    if marker < 0:
        raise AssertionError("write_verdict's heredoc terminator is not in run-pass.sh")
    end = text.index("\n}\n", marker) + 3
    return text[start:end]


def write_verdict(outdir, rc, exit_reason=None, gate_log=None):
    script = tempfile.NamedTemporaryFile("w", suffix=".sh", delete=False)
    script.write(extract("write_verdict"))
    script.close()
    # The writer reads the pass's own OUT, not a variable of its own: that is how run-pass.sh calls
    # it, and a test that passed a different name would be testing a different function.
    env = {"PATH": "/usr/bin:/bin", "OUT": str(outdir), "VERDICT_RC": str(rc),
           "GITHUB_RUN_ID": "test-run", "VARIANT": "control"}
    result = subprocess.run(["bash", "-c", f'. "{script.name}"; write_verdict "$VERDICT_RC"'],
                            capture_output=True, text=True, env=env)
    pathlib.Path(script.name).unlink()
    if result.returncode != 0:
        raise AssertionError(f"writer failed: {result.stderr[-400:]}")
    return json.loads((outdir / "verdict.json").read_text())


def make_lane(tmp, rc, reason="completed without die", phases=PHASES, gate=None):
    lane = pathlib.Path(tmp)
    (lane / "phases.txt").write_text(phases)
    (lane / "exit-code.txt").write_text(f"rc={rc}\nreason={reason}\nat=2026-12-22T09:11:40Z\n")
    if gate:
        (lane / "stream-gate.log").write_text(gate)
    return lane


def main():
    cases = 0
    failures = 0

    def check(name, condition, detail=""):
        nonlocal cases, failures
        cases += 1
        if condition:
            print(f"ok   {name}")
        else:
            failures += 1
            print(f"FAIL {name} {detail}")

    with tempfile.TemporaryDirectory() as tmp:
        lane = make_lane(tmp, 0)
        doc = write_verdict(lane, 0)
        check("pass: verdict is PASS", doc["verdict"] == "PASS", doc.get("verdict"))
        check("pass: rc carried", doc["rc"] == 0, doc.get("rc"))
        check("pass: boot phase from phases.txt", doc["phases"]["boot_s"] == 693.2,
              doc["phases"])
        check("pass: settle phase from phases.txt", doc["phases"]["settle_s"] == 1800.0,
              doc["phases"])
        check("pass: schema named", doc["schema"] == "verdict/1", doc.get("schema"))
        check("atomic: no temporary file left", not (lane / "verdict.json.tmp").exists())

    with tempfile.TemporaryDirectory() as tmp:
        lane = make_lane(tmp, 1, reason="the image under test did not reach boot_completed")
        doc = write_verdict(lane, 1)
        check("failed: verdict is FAIL", doc["verdict"] == "FAIL", doc.get("verdict"))
        check("failed: reason carried", doc["reason"] == "the image under test did not reach "
                                                     "boot_completed", doc.get("reason"))

    with tempfile.TemporaryDirectory() as tmp:
        lane = make_lane(tmp, 1, gate="2026-12-22T09:00:00Z HARNESS-STREAM-HARDSTOP guest stream "
                                      "ended at 2026-12-22T09:00:00Z\n")
        doc = write_verdict(lane, 1)
        check("hardstop: verdict is LOG_BRANCH_STALLED", doc["verdict"] == "LOG_BRANCH_STALLED",
              doc.get("verdict"))

    with tempfile.TemporaryDirectory() as tmp:
        lane = make_lane(tmp, 0, phases="# nothing was recorded\n")
        doc = write_verdict(lane, 0)
        check("unfilled: phases are null, not invented",
              doc["phases"] == {"boot_s": None, "settle_s": None, "pass_s": None}, doc["phases"])

    print(f"{cases - failures}/{cases} cases pass")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
