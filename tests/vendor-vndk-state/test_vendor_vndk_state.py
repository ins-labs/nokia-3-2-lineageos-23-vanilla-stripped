#!/usr/bin/env python3
"""The offline VNDK pin says what happened, on every way out.

pin_vendor_vndk() in scripts/lib.sh writes ro.vndk.version into the disk's vendor build.prop before
the VM boots. Until now every failure was a milestone and nothing else, so run-pass.sh could not
tell a pin that landed from a pin that did not, and run 50983282755 flashed an image with no VNDK
and spent 25 minutes restarting surfaceflinger, netd and the audio HAL.

This extracts the real function out of scripts/lib.sh and runs it against stubs that take each of
the three exits a non-root test can reach - no vendor extent, losetup refused, mount refused - and
requires that each one leaves `failed: <reason>` in $out/vendor-vndk.state, the file run-pass.sh
reads before it flashes anything. The ok path needs a real mount and is exercised on a lane.

usage: tests/vendor-vndk-state/test_vendor_vndk_state.py
exit:  0 when every case behaved, 1 when one did not
"""
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
LIB = ROOT / "scripts" / "lib.sh"

fails = 0
total = 0


def check(ok, what):
    global fails, total
    total += 1
    if ok:
        print("ok   %s" % what)
    else:
        fails += 1
        print("FAIL %s" % what)


def extract_function(src, name):
    """The function body by brace count, so the test runs the shipped code and not a copy."""
    start = src.index("%s() {" % name)
    i = src.index("{", start)
    depth = 0
    for j in range(i, len(src)):
        if src[j] == "{":
            depth += 1
        elif src[j] == "}":
            depth -= 1
            if depth == 0:
                return src[start:j + 1]
    raise SystemExit("could not find the end of %s()" % name)


def run_case(tmp, lp_out, sudo_script, want):
    work = pathlib.Path(tmp)
    work.mkdir(parents=True, exist_ok=True)
    (work / "lp-vendor.py").write_text(
        "import sys\n"
        + ("sys.stdout.write(%r)\n" % lp_out if lp_out else "")
    )
    bindir = work / "bin"
    bindir.mkdir(exist_ok=True)
    (bindir / "sudo").write_text(sudo_script)
    (bindir / "sudo").chmod(0o755)
    out = work / "out"
    out.mkdir(exist_ok=True)
    raw = work / "raw.img"
    raw.write_bytes(b"\0" * 4096)
    script = "%s\npin_vendor_vndk '%s' '%s'\n" % (
        extract_function(LIB.read_text(), "pin_vendor_vndk"), raw, out)
    env = {"PATH": "%s:/usr/bin:/bin" % bindir, "HOME": str(work)}
    proc = subprocess.run(["bash", "-c", "set -u\n" + script],
                          capture_output=True, text=True, env=env, cwd=str(work))
    state = (out / "vendor-vndk.state")
    got = state.read_text().strip() if state.exists() else ""
    check(got.startswith(want),
          "%s -> state %r" % (want, got or "NO FILE"))
    if proc.returncode != 0 and not got:
        print(proc.stdout[-400:], proc.stderr[-400:])
    return got


def main():
    with tempfile.TemporaryDirectory() as tmp:
        run_case(pathlib.Path(tmp) / "a", "", "#!/bin/sh\nexit 1\n",
                 "failed: no vendor extent found in super")
    with tempfile.TemporaryDirectory() as tmp:
        run_case(pathlib.Path(tmp) / "b", "4096 8192\n", "#!/bin/sh\nexit 1\n",
                 "failed: losetup failed at 4096+8192")
    with tempfile.TemporaryDirectory() as tmp:
        run_case(pathlib.Path(tmp) / "c", "4096 8192\n",
                 "#!/bin/sh\ncase \"$1\" in\n"
                 "  losetup) echo /dev/loop9 ;;\n"
                 "  mount) exit 1 ;;\n"
                 "  *) exit 0 ;;\n"
                 "esac\n",
                 "failed: mount failed on /dev/loop9 at 4096+8192")
    print("%d/%d cases behaved" % (total - fails, total))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
