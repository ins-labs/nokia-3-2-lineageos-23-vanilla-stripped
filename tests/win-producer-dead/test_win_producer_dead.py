#!/usr/bin/env python3
"""A capture producer that init recorded as dead is not something to wait 900 s for.

Run 50992072790 printed, at guest uptime 14.775:

    init: Service 'harness-win' (pid 276) exited with status 1 oneshot service took 1.595000 s

and then the pass waited the full 900 s window for HARNESS-WIN-PNG, which only that script can
print, before failing at win-png-missing. verify_win_capture knew two guest-side endings
(HARNESS-WIN-FAIL, HARNESS-WIN-END) and neither can be printed by a script that is gone.

This runs the real verify_win_capture and win_producer_die out of scripts/lib.sh against a
serial.log, with milestone/die stubbed, and checks both directions: a dead producer fails at once
with the init line in the milestones, and a live one still gets the full wait.
"""
import pathlib
import subprocess
import tempfile
import time
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
LIB = ROOT / "scripts/lib.sh"
FUNCS = ("win_producer_die", "verify_win_capture")

DEAD = """[   13.169530][    T1] init: starting service 'harness-win'...
[   13.200673][    T1] init: ... started service 'harness-win' has pid 276
[   14.775709][    T1] init: Service 'harness-win' (pid 276) exited with status 1 oneshot service took 1.595000 seconds in background
[  311.036763][    T1] init: Service 'foo' exited with status 0 oneshot service took 0.1 seconds
"""
ALIVE = """[   13.169530][    T1] init: starting service 'harness-win'...
HARNESS-WIN-ENTER uptime=14 flag=yes
[  311.036763][    T1] init: Service 'harness-ident' (pid 1138) exited with status 0 oneshot service took 1.163000 seconds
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


class ProducerDead(unittest.TestCase):
    def test_dead_producer_fails_fast_and_names_init(self):
        proc, elapsed, ms = run(DEAD)
        self.assertNotEqual(proc.returncode, 0, "a dead producer must not be waited on")
        self.assertLess(elapsed, 5, f"took {elapsed:.1f}s: the wait loop did not see the death")
        self.assertIn("win-producer-dead", ms)
        self.assertIn("pid 276", ms)
        self.assertIn("exited with status 1", proc.stderr)
        # The named cause, not the generic missing-PNG one.
        self.assertNotIn("win-png-missing", ms)

    def test_alive_producer_still_gets_the_wait(self):
        proc, elapsed, ms = run(ALIVE, timeout=5)
        # timeout(1) kills it at 5 s, which is the point: it was still waiting.
        self.assertEqual(proc.returncode, 124, f"returned {proc.returncode} after {elapsed:.1f}s")
        self.assertIn("win-png-wait", ms)
        self.assertNotIn("win-producer-dead", ms)

    def test_status_zero_exit_is_not_a_death(self):
        # A harness-win that finished its capture exits 0 and has printed HARNESS-WIN-END, which
        # the loop already handles; a status-0 exit must not be read as a death.
        proc, elapsed, ms = run(ALIVE.replace("exited with status 0 oneshot service took 1.163000",
                                              "exited with status 0 oneshot service took 1.163000")
                                + "[  400.000000][    T1] init: Service 'harness-win' (pid 276) "
                                  "exited with status 0 oneshot service took 380.0 seconds in background\n",
                                timeout=5)
        self.assertEqual(proc.returncode, 124)
        self.assertNotIn("win-producer-dead", ms)


if __name__ == "__main__":
    unittest.main()
