#!/usr/bin/env python3
"""A capture that died in an earlier boot is not a verdict about this one.

serial.log spans more than one boot in this harness - vm.sh:389 anchors boot_completed on the
HARNESS-BOOT-IDENT nonce for exactly that reason. win_producer_die's first version grepped the
whole file, so a capture that init recorded as dead in boot 1 would fail a pass whose boot 2
capture was alive: a gate judging a boot it was not asked about, which is the same class of defect
as the one this branch exists to repair.

This runs the real win_producer_die and verify_win_capture out of scripts/lib.sh against serial
logs that hold two boots, and checks three directions:

  1. dead in boot 1, alive in boot 2, with the boot-2 anchor present: the pass keeps waiting for
     the PNG instead of dying on the earlier boot's line;
  2. the same log with the anchor removed: it dies, and the milestone and the reason both say the
     search had no anchor and covered every boot, so an unbounded search is visible in the verdict;
  3. dead in boot 1 and dead again in boot 2, anchored: it still dies at once, so bounding the
     search did not blind it to a real death in the boot under test.
"""
import pathlib
import subprocess
import tempfile
import time
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
LIB = ROOT / "scripts/lib.sh"
FUNCS = ("win_producer_die", "verify_win_capture")

BOOT1_DEAD = """[   13.169530][    T1] init: starting service 'harness-win'...
[   13.200673][    T1] init: ... started service 'harness-win' has pid 276
[   14.775709][    T1] init: Service 'harness-win' (pid 276) exited with status 1 oneshot service took 1.595000 seconds in background
[  311.036763][    T1] init: Service 'harness-ident' (pid 1138) exited with status 0 oneshot service took 1.163000 seconds
[  400.000000][    T1] init: Service 'harness-win' (pid 276) exited with status 1 oneshot service took 380.0 seconds in background
"""

BOOT2_ANCHOR = """[    4.900000][    T1] init: starting service 'harness-ident'...
HARNESS-BOOT-IDENT nonce=nonce-boot-2 uptime=5
[   13.169530][    T1] init: starting service 'harness-win'...
[   13.200673][    T1] init: ... started service 'harness-win' has pid 901
HARNESS-WIN-ENTER uptime=14 flag=yes
"""

BOOT2_DEAD = """[   20.100000][    T1] init: Service 'harness-win' (pid 901) exited with status 1 oneshot service took 6.9 seconds in background
"""


def extract(name):
    text = LIB.read_text()
    start = text.index(f"{name}() {{")
    end = text.index("\n}\n", start) + 3
    return text[start:end]


def run(serial_text, timeout=None):
    tmp = pathlib.Path(tempfile.mkdtemp())
    out = tmp / "out"
    (out / "hostshare").mkdir(parents=True)
    (out / "serial.log").write_text(serial_text)
    funcs = tmp / "funcs.sh"
    funcs.write_text(
        "\n".join(extract(n) for n in FUNCS)
        + """
milestone() { printf '%s %s\\n' "$2" "$3" >> "$1/milestones.txt"; }
die() { printf 'DIE: %s\\n' "$*" >&2; exit 1; }
"""
    )
    script = '. "$1"; OUT="$2"; WIN_PNG_WAIT="${WIN_PNG_WAIT:-900}"; verify_win_capture "$OUT"'
    cmd = ["bash", "-c", script, "bash", str(funcs), str(out)]
    if timeout:
        cmd = ["timeout", str(timeout)] + cmd
    started = time.time()
    proc = subprocess.run(cmd, capture_output=True, text=True)
    elapsed = time.time() - started
    ms = out / "milestones.txt"
    return proc, elapsed, (ms.read_text() if ms.exists() else "")


class ProducerBootBound(unittest.TestCase):
    def test_dead_in_boot_1_alive_in_boot_2_keeps_waiting(self):
        proc, elapsed, ms = run(BOOT1_DEAD + BOOT2_ANCHOR, timeout=5)
        self.assertEqual(proc.returncode, 124,
                         f"returned {proc.returncode} after {elapsed:.1f}s: an earlier boot's death "
                         f"decided this boot. stderr={proc.stderr!r} milestones={ms!r}")
        self.assertIn("win-png-wait", ms)
        self.assertNotIn("win-producer-dead", ms)

    def test_no_anchor_dies_and_names_the_unbounded_search(self):
        proc, elapsed, ms = run(BOOT1_DEAD + BOOT2_ANCHOR.replace(
            "HARNESS-BOOT-IDENT nonce=nonce-boot-2 uptime=5\n", ""))
        self.assertNotEqual(proc.returncode, 0, "a dead producer must not be waited on")
        self.assertLess(elapsed, 5, f"took {elapsed:.1f}s: the wait loop did not see the death")
        self.assertIn("win-producer-dead-unbounded", ms)
        self.assertIn("no HARNESS-BOOT-IDENT anchor", ms)
        # The reason has to carry the fallback too, not only the milestone.
        self.assertIn("no HARNESS-BOOT-IDENT anchor", proc.stderr)
        self.assertIn("earlier boot", proc.stderr)

    def test_dead_again_in_boot_2_still_fails_at_once(self):
        proc, elapsed, ms = run(BOOT1_DEAD + BOOT2_ANCHOR + BOOT2_DEAD)
        self.assertNotEqual(proc.returncode, 0, "a death in the boot under test must fail the pass")
        self.assertLess(elapsed, 5, f"took {elapsed:.1f}s: the wait loop did not see the death")
        self.assertIn("win-producer-dead", ms)
        self.assertIn("pid 901", ms, "the bounded search found the earlier boot's line, not this one")
        self.assertNotIn("win-producer-dead-unbounded", ms)
        self.assertIn("in this boot", proc.stderr)


if __name__ == "__main__":
    unittest.main()
