#!/usr/bin/env python3
"""The guest identity marker must not be able to die with the capture.

Run 50992072790: init started harness-win on late-init at guest uptime 13.169 and reaped it with
status 1 at uptime 14.775, 1.595 s later, before its first console line. HARNESS-IMAGE-PROPS is
printed ~40 lines into that script, after the boot_completed wait, the adb bootstrap and a /data
write, so the marker the identity gate compares was never printed; the pass fell back to adb, and
the adb snapshot is gated on a HARNESS-ADB sample the same dead script prints.

This runs the real scripts/harness-vendor/harness-image-props.sh - the service that fixes that
coupling - with a stubbed getprop and sha256sum, and checks three things:
  1. it prints one HARNESS-IMAGE-PROPS line carrying fingerprint, id, release and a 64-hex
     build.prop hash, which is the exact shape run-pass.sh parses (run-pass.sh:952-956);
  2. it does that with no /data, no logcat and no framework: nothing on PATH but the two stubs and
     coreutils, so a service that dies with the capture cannot take identity with it;
  3. the rc starts it on `boot`, the trigger harness-probe printed on in the same run, and
     vendor_inject_harness injects it because it injects every *.sh in harness-vendor.
"""
import os
import pathlib
import re
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/harness-vendor/harness-image-props.sh"
RC = ROOT / "scripts/harness-vendor/zz-harness-serial.rc"

STUB_GETPROP = """#!/bin/sh
case "$1" in
  ro.build.fingerprint) echo "google/lineage_arm64_bvN4/generic_arm64:16/BP4A.251205.006/eng.andrew:userdebug/release-keys" ;;
  ro.build.id) echo "BP4A.251205.006" ;;
  ro.build.version.release) echo "16" ;;
  *) echo "" ;;
esac
"""
# sha256sum prints nothing and exits 1 for a file it cannot read, which is the case the marker
# has to report as `unreadable` rather than as a hash.
STUB_SHA = """#!/bin/sh
[ -f "$1" ] || exit 1
echo "0f1e2d3c4b5a69788796a5b4c3d2e1f00f1e2d3c4b5a69788796a5b4c3d2e1f0  $1"
"""


class GuestImageProps(unittest.TestCase):
    def run_marker(self, build_prop=True):
        tmp = pathlib.Path(tempfile.mkdtemp())
        bindir = tmp / "bin"
        bindir.mkdir()
        for name, body in (("getprop", STUB_GETPROP), ("sha256sum", STUB_SHA)):
            p = bindir / name
            p.write_text(body)
            p.chmod(0o755)
        prop = tmp / "build.prop"
        if build_prop:
            prop.write_text("ro.build.id=BP4A.251205.006\n")
        console = tmp / "console.log"
        console.write_text("")
        env = {
            # No /data, no logcat, no framework: only the two stubs and coreutils.
            "PATH": f"{bindir}:/usr/bin:/bin",
            "HARNESS_CONSOLE": str(console),
            "HARNESS_BUILD_PROP": str(prop),
        }
        proc = subprocess.run(["sh", str(SCRIPT)], env=env, capture_output=True, text=True)
        return proc, console.read_text()

    def test_marker_shape(self):
        proc, out = self.run_marker()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        lines = [l for l in out.splitlines() if l.startswith("HARNESS-IMAGE-PROPS ")]
        self.assertEqual(len(lines), 1, out)
        line = lines[0]
        self.assertIn("fingerprint=google/lineage_arm64_bvN4/generic_arm64:16/", line)
        self.assertIn("id=BP4A.251205.006", line)
        self.assertIn("release=16", line)
        self.assertRegex(line, r"buildprop_sha256=[0-9a-f]{64}\b")
        self.assertRegex(line, r"uptime=[0-9]+\b")
        # The same two fields run-pass.sh:954-956 sed out of this line.
        self.assertTrue(re.search(r"fingerprint=(\S+)", line))
        self.assertTrue(re.search(r" release=(\S+)", line))

    def test_marker_without_build_prop_says_unreadable(self):
        proc, out = self.run_marker(build_prop=False)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("buildprop_sha256=unreadable", out)
        # unreadable is a value the gate refuses (run-pass.sh:984), not a pass.
        self.assertNotRegex(out, r"buildprop_sha256=[0-9a-f]{64}")

    def test_rc_starts_it_on_boot(self):
        rc = RC.read_text()
        self.assertIn("service harness-image-props /system/bin/sh /vendor/etc/harness-image-props.sh", rc)
        boot = rc.split("\non boot\n", 1)[1].split("\n\n", 1)[0]
        self.assertIn("start harness-image-props", boot)
        self.assertIn("oneshot", rc.split("service harness-image-props", 1)[1].split("\n\n", 1)[0])
        # vendor_inject_harness injects `ls *.sh` out of harness-vendor, so being there is the
        # whole requirement for the file to reach /vendor/etc in the flashed image.
        self.assertTrue(SCRIPT.is_file())
        self.assertEqual(SCRIPT.parent.name, "harness-vendor")


if __name__ == "__main__":
    unittest.main()
