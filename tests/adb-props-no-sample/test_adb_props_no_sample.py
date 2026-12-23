#!/usr/bin/env python3
"""The adb snapshot must not be gated on a guest line the capture script prints.

read_image_adb_props refused to touch adb until a fresh `HARNESS-ADB phase=monitor ... adb_enabled=1
... usb_state=adb adbd=running` sample appeared in serial.log. The only writer of that line is
harness-win.sh's adb_diag. On run 50992072790 init reaped harness-win at guest uptime 14.775, so
no such sample could ever exist; the function then spent its whole 120 s deadline in the wait
branch (the pass's 07:42:57 -> 07:44:58 gap is exactly that deadline) and never ran `adb devices`
or `adb shell getprop`. The artifact reported "no complete getprop snapshot" about a transport
nobody had asked, and the identity gate compared an empty device string to the image fingerprint.

The sample is now a preference with a grace period. What counts as complete is unchanged: getprop
must carry ro.system.build.fingerprint and ro.build.version.release or the read is refused.

This runs the real read_image_adb_props out of scripts/vm.sh against a stub adb, with an empty
serial.log, and checks all three: it reaches adb with no sample, it still refuses an incomplete
snapshot, and it still prefers the sample when one is there.
"""
import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
VM = ROOT / "scripts/vm.sh"

FULL = """[ro.build.version.release]: [16]
[ro.build.version.sdk]: [36]
[ro.system.build.fingerprint]: [google/lineage_arm64_bvN4/generic_arm64:16/BP4A.251205.006/eng.andrew:userdebug/release-keys]
"""
PARTIAL = """[ro.build.version.release]: [16]
[ro.build.version.sdk]: [36]
"""

ADB = """#!/bin/sh
# adb devices -l | adb -s <serial> shell getprop | adb connect <serial> | adb -s <serial> shell true
case "$1" in
  devices) printf 'List of devices attached\\nemulator-5554\\tdevice product:virtio_arm64only\\n'; exit 0 ;;
  connect) echo "connected to $2"; exit 0 ;;
  -s)
    shift 2
    case "$1" in
      shell)
        shift
        case "$1" in
          getprop) cat "%(props)s" ;;
          *) : ;;
        esac ;;
      reconnect) : ;;
    esac
    exit 0 ;;
esac
exit 0
"""

SAMPLE = ("HARNESS-ADB phase=monitor uptime=104 system_server=1333 adb_enabled=1 "
          "persistent_usb=adb usb_config=adb usb_state=adb adbd=running bootanim=stopped\n")


def extract(name):
    text = VM.read_text()
    start = text.index(f"{name}() {{")
    end = text.index("\n}\n", start) + 3
    return text[start:end]


def run(props_text, serial_text="", sample_after=None, grace="0"):
    tmp = pathlib.Path(tempfile.mkdtemp())
    out = tmp / "out"
    out.mkdir()
    (out / "serial.log").write_text(serial_text)
    props = tmp / "props.txt"
    props.write_text(props_text)
    bindir = tmp / "bin"
    bindir.mkdir()
    adb = bindir / "adb"
    adb.write_text(ADB % {"props": props})
    adb.chmod(0o755)
    funcs = tmp / "funcs.sh"
    funcs.write_text(extract("read_image_adb_props"))
    env = {
        "PATH": f"{bindir}:/usr/bin:/bin",
        # No grace and a short deadline: the point is the code path, not the wait. The one case
        # that supplies a sample keeps the grace, because a sample written a second in is exactly
        # what the grace is for.
        "ADB_PROPS_GRACE": grace,
        "ADB_PROPS_DEADLINE": "8",
    }
    script = '. "$1"; ADB_SERIAL=127.0.0.1:5555; read_image_adb_props "$2"'
    # The function only counts a sample written after it started (it records the serial.log size
    # and tails from there), which is exactly the freshness rule under test: append it mid-call.
    writer = None
    if sample_after is not None:
        writer = subprocess.Popen(["sh", "-c", "sleep %s; cat >> %s/serial.log" % (sample_after, out)],
                                  stdin=subprocess.PIPE, text=True)
        writer.stdin.write(SAMPLE)
        writer.stdin.close()
    proc = subprocess.run(["bash", "-c", script, "bash", str(funcs), str(out)],
                          env=env, capture_output=True, text=True)
    if writer is not None:
        writer.wait(timeout=30)
    diag = (out / "adb-image-transport.log").read_text()
    got = (out / "device-props.txt").read_text()
    return proc, diag, got


class AdbPropsWithoutSample(unittest.TestCase):
    def test_no_sample_still_asks_adb(self):
        proc, diag, got = run(FULL)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("trying adb anyway", diag)
        self.assertIn("shell getprop", diag)
        self.assertIn("fingerprint and release present", diag)
        self.assertIn("ro.system.build.fingerprint", got)

    def test_incomplete_snapshot_is_still_refused(self):
        proc, diag, got = run(PARTIAL)
        self.assertNotEqual(proc.returncode, 0, "an incomplete snapshot must not be accepted")
        self.assertIn("fingerprint or release missing", diag)
        self.assertEqual(got.strip(), "")

    def test_sample_present_keeps_the_preference(self):
        proc, diag, got = run(FULL, sample_after=1, grace="15")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("guest ready:", diag)
        self.assertNotIn("trying adb anyway", diag)
        self.assertIn("ro.system.build.fingerprint", got)


if __name__ == "__main__":
    unittest.main()
