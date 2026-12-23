#!/usr/bin/env python3
"""The repair's own failure paths, exercised instead of assumed.

Three branches were added to the guest scripts on this branch and none of them had a suite: the
ERRDEST path taken when the console cannot be opened for stderr, and the two SKIP paths taken when
the identity script is missing or fails when the capture runs it. Untested branches inside the file
being repaired are how the original defect stayed green, so they are covered here.

What each case pins down:

  - an unopenable console does not kill the script at the `exec`: the ERRDEST line reaches stderr,
    and the script goes on to attempt its marker, which is the difference between "recorded and
    carried on" and "died at line one";
  - the same script with a writable console takes the exec, prints the marker and says nothing
    about ERRDEST, so the guard does not shadow the normal path;
  - harness-win.sh with an unopenable console still reaches its own gate and exits 0, which it
    could not do if the redirection had ended the shell;
  - harness-win.sh prints HARNESS-WIN-ENTER before the harness-win.on gate, which is what lets the
    host tell "never ran" from "ran and died here";
  - emit_image_props, the capture's second chance, says which SKIP case it is in (missing script,
    failing script) and, when the script is there, produces the marker by running that same
    implementation rather than a copy of it.
"""
import os
import pathlib
import re
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
IDENTITY = ROOT / "scripts/harness-vendor/harness-image-props.sh"
WIN = ROOT / "scripts/harness-vendor/harness-win.sh"

STUB_GETPROP = """#!/bin/sh
case "$1" in
  ro.build.fingerprint) echo "google/lineage_arm64_bvN4/generic_arm64:16/BP4A.251205.006/eng:userdebug/release-keys" ;;
  ro.build.id) echo "BP4A.251205.006" ;;
  ro.build.version.release) echo "16" ;;
  *) echo "" ;;
esac
"""
STUB_SHA = """#!/bin/sh
[ -f "$1" ] || exit 1
echo "0f1e2d3c4b5a69788796a5b4c3d2e1f00f1e2d3c4b5a69788796a5b4c3d2e1f0  $1"
"""
# Whatever the shell calls a failed redirection: dash says "cannot create", bash "No such file or
# directory". The case asserts that a second one follows the ERRDEST line, not the wording.
REDIRECT_ERROR = re.compile(r"cannot create|No such file or directory|Permission denied|not a directory")

UNWRITABLE = "/nonexistent-harness-console/console"


def extract(name):
    text = WIN.read_text()
    start = text.index(f"{name}() {{")
    end = text.index("\n}\n", start) + 3
    return text[start:end]


class ErrDest(unittest.TestCase):
    def run_identity(self, console):
        tmp = pathlib.Path(tempfile.mkdtemp())
        bindir = tmp / "bin"
        bindir.mkdir()
        for name, body in (("getprop", STUB_GETPROP), ("sha256sum", STUB_SHA)):
            p = bindir / name
            p.write_text(body)
            p.chmod(0o755)
        prop = tmp / "build.prop"
        prop.write_text("ro.build.id=BP4A.251205.006\n")
        env = {
            "PATH": f"{bindir}:/usr/bin:/bin",
            "HARNESS_CONSOLE": str(console),
            "HARNESS_BUILD_PROP": str(prop),
        }
        return subprocess.run(["sh", str(IDENTITY)], env=env, capture_output=True, text=True)

    def test_unopenable_console_is_reported_and_survived(self):
        proc = self.run_identity(UNWRITABLE)
        self.assertIn("HARNESS-IMAGE-PROPS-ERRDEST", proc.stderr,
                      f"the guard did not report itself: {proc.stderr!r}")
        after = proc.stderr.split("HARNESS-IMAGE-PROPS-ERRDEST", 1)[1]
        self.assertTrue(REDIRECT_ERROR.search(after),
                        "nothing followed the ERRDEST line: the script stopped at the redirection "
                        f"instead of carrying on to its marker. stderr={proc.stderr!r}")

    def test_writable_console_takes_the_exec_and_says_nothing(self):
        tmp = pathlib.Path(tempfile.mkdtemp())
        console = tmp / "console.log"
        console.write_text("")
        proc = self.run_identity(console)
        out = console.read_text()
        self.assertNotIn("ERRDEST", proc.stderr)
        self.assertNotIn("ERRDEST", out)
        self.assertTrue(any(l.startswith("HARNESS-IMAGE-PROPS ") for l in out.splitlines()),
                        f"no marker on a writable console: {out!r}")

    def run_win(self, console):
        env = dict(os.environ)
        env["HARNESS_CONSOLE"] = str(console)
        return subprocess.run(["sh", str(WIN)], env=env, capture_output=True, text=True)

    def test_capture_survives_an_unopenable_console(self):
        proc = self.run_win(UNWRITABLE)
        self.assertIn("HARNESS-WIN-ERRDEST", proc.stderr,
                      f"the guard did not report itself: {proc.stderr!r}")
        # The gate below the guard ends the script with 0 when harness-win.on is absent; a shell
        # that died at the exec could not have got there.
        self.assertEqual(proc.returncode, 0,
                         f"harness-win.sh exited {proc.returncode} instead of reaching its gate")

    def test_enter_is_the_first_line_before_the_gate(self):
        # The console is a tty on the device, where `say`'s `> $OUT` neither truncates nor rewinds.
        # A regular file would be truncated by every say, so the sink here is stdout: it keeps the
        # write order the console shows, which is what the case is about.
        env = dict(os.environ)
        env["HARNESS_CONSOLE"] = "/dev/stdout"
        proc = subprocess.run(["sh", str(WIN)], env=env, capture_output=True, text=True)
        lines = [l for l in proc.stdout.splitlines() if l.strip()]
        self.assertEqual(proc.returncode, 0, f"rc={proc.returncode} stderr={proc.stderr!r}")
        self.assertTrue(lines and lines[0].startswith("HARNESS-WIN-ENTER "),
                        f"first console line is not ENTER: {lines[:3]}")
        self.assertIn("flag=no", lines[0])
        self.assertEqual(lines[1], "HARNESS-WIN-OFF", f"second line is not the gate: {lines[:3]}")


class IdentitySkip(unittest.TestCase):
    def run_emit(self, image_props_sh, console, extra_env=None):
        tmp = pathlib.Path(tempfile.mkdtemp())
        funcs = tmp / "funcs.sh"
        funcs.write_text(
            extract("emit_image_props")
            + """
say() { echo "$*" > "$OUT"; }
"""
        )
        env = {
            "PATH": f"{tmp}:/usr/bin:/bin",
            "OUT": str(console),
            "IMAGE_PROPS_SH": str(image_props_sh),
            "SH_BIN": "sh",
            "HARNESS_CONSOLE": str(console),
        }
        env.update(extra_env or {})
        script = '. "$1"; emit_image_props'
        return subprocess.run(["sh", "-c", script, "sh", str(funcs)], env=env,
                              capture_output=True, text=True), pathlib.Path(console)

    def test_missing_identity_script_names_the_missing_file(self):
        tmp = pathlib.Path(tempfile.mkdtemp())
        console = tmp / "console.log"
        console.write_text("")
        proc, path = self.run_emit("/nonexistent/harness-image-props.sh", console)
        out = path.read_text()
        self.assertIn("HARNESS-IMAGE-PROPS-SKIP /nonexistent/harness-image-props.sh is not in the image", out)

    def test_failing_identity_script_is_named_not_silent(self):
        tmp = pathlib.Path(tempfile.mkdtemp())
        console = tmp / "console.log"
        console.write_text("")
        broken = tmp / "broken.sh"
        broken.write_text("#!/bin/sh\nexit 1\n")
        broken.chmod(0o755)
        proc, path = self.run_emit(broken, console)
        out = path.read_text()
        self.assertIn("HARNESS-IMAGE-PROPS-SKIP the identity script failed when the capture ran it", out)

    def test_present_identity_script_produces_the_marker_through_the_same_file(self):
        tmp = pathlib.Path(tempfile.mkdtemp())
        console = tmp / "console.log"
        console.write_text("")
        bindir = tmp / "bin"
        bindir.mkdir()
        for name, body in (("getprop", STUB_GETPROP), ("sha256sum", STUB_SHA)):
            p = bindir / name
            p.write_text(body)
            p.chmod(0o755)
        prop = tmp / "build.prop"
        prop.write_text("ro.build.id=BP4A.251205.006\n")
        proc, path = self.run_emit(IDENTITY, console, {
            "PATH": f"{bindir}:/usr/bin:/bin",
            "HARNESS_BUILD_PROP": str(prop),
        })
        out = path.read_text()
        marker = [l for l in out.splitlines() if l.startswith("HARNESS-IMAGE-PROPS ")]
        self.assertTrue(marker, f"the capture did not produce the marker: {out!r} stderr={proc.stderr!r}")
        self.assertIn("buildprop_sha256=0f1e2d3c", marker[0])
        self.assertNotIn("SKIP", out)


if __name__ == "__main__":
    unittest.main()
