#!/usr/bin/env python3
"""The Verdict step has to report the reason the pass recorded, not a missing file.

Run 51256051532: the pass ran, wrote rc=1 and a settle reason into out-control/exit-code.txt, and
its fail-fast killed the process group before the step that writes pass-control.rc could run. The
Verdict step then said "the pass never wrote an exit status (it did not start or the step was
cancelled)" - a false headline over a true reason that was sitting next to it in exit-code.txt.

This runs the real `run:` block of the workflow's Verdict step, lifted out of
.github/workflows/lane-boot-control.yml with its own indentation stripped, against four states of
the evidence directory:

  1. the shape of that run: a reason in exit-code.txt, no status file - it must fail and name the
     reason, and it must not claim the pass did not start;
  2. neither the status file nor a reason - only then is "did not start" the honest answer;
  3. status 0 - success;
  4. a non-zero status with a reason also present - the status file is the product of the pass and
     wins, so the step exits with it.

The step is read from the workflow rather than copied here on purpose: a copy would keep passing
after the workflow changed.
"""
import pathlib
import re
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github" / "workflows" / "lane-boot-control.yml"


def verdict_script():
    """The Verdict step's run block, dedented, exactly as the workflow holds it."""
    lines = WORKFLOW.read_text().splitlines()
    start = None
    for i, line in enumerate(lines):
        if re.match(r"^\s*- name: Verdict\s*$", line):
            start = i
            break
    if start is None:
        raise AssertionError("no '- name: Verdict' step in the workflow")
    run_at = None
    for j in range(start + 1, len(lines)):
        if re.match(r"^\s*- name: ", lines[j]):
            break
        if re.match(r"^\s*run: \|\s*$", lines[j]):
            run_at = j
            break
    if run_at is None:
        raise AssertionError("the Verdict step has no 'run: |' block")
    indent = len(lines[run_at]) - len(lines[run_at].lstrip())
    body = []
    for line in lines[run_at + 1:]:
        if line.strip() and (len(line) - len(line.lstrip())) <= indent:
            break
        body.append(line[indent + 2:] if line.strip() else "")
    return "\n".join(body) + "\n"


SETTLE_REASON = ("settle: the guest clock reached 1831.921653s of 2490.337s after 2403s of host "
                 "time, 600s past the budget; the guest is not advancing and this is not a settle")


def run_verdict(rc_file_value, reason=None, script=None):
    tmp = pathlib.Path(tempfile.mkdtemp())
    out = tmp / "romtest" / "out-control"
    out.mkdir(parents=True)
    rc_path = tmp / "romtest" / "pass-control.rc"
    if rc_file_value is not None:
        rc_path.write_text(f"{rc_file_value}\n")
    if reason is not None:
        (out / "exit-code.txt").write_text(
            f"rc=1\nreason={reason}\nat=2026-12-23T06:32:30Z\n")
    env = {
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "ROM_WORK": str(tmp / "romtest"),
        "PASS_RC": str(rc_path),
        "PASS_LOG": str(tmp / "romtest" / "pass-control.out"),
    }
    proc = subprocess.run(["bash", "-c", script or verdict_script()], env=env,
                          capture_output=True, text=True)
    return proc, proc.stdout + proc.stderr


class VerdictStep(unittest.TestCase):
    def test_reason_survives_a_missing_status_file(self):
        # The shape of run 51256051532: killed before pass-control.rc, reason in exit-code.txt.
        proc, out = run_verdict(None, SETTLE_REASON)
        self.assertNotEqual(proc.returncode, 0, "a failed pass must fail the verdict step")
        self.assertIn("status file missing; reason from exit-code.txt:", out,
                      f"the reason was not reported: {out!r}")
        self.assertIn("the guest is not advancing and this is not a settle", out)
        self.assertNotIn("did not start", out,
                         f"the step still claims the pass never started: {out!r}")

    def test_no_status_and_no_reason_says_it_did_not_start(self):
        proc, out = run_verdict(None, None)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("did not start", out, f"out={out!r}")
        self.assertNotIn("reason from exit-code.txt", out)

    def test_zero_status_is_a_pass(self):
        proc, out = run_verdict(0)
        self.assertEqual(proc.returncode, 0, f"out={out!r}")
        self.assertIn("VERDICT: pass succeeded", out)

    def test_status_file_wins_when_both_are_present(self):
        proc, out = run_verdict(3, SETTLE_REASON)
        self.assertEqual(proc.returncode, 3, f"out={out!r}")
        self.assertIn("VERDICT: pass exited 3", out)


if __name__ == "__main__":
    unittest.main()
