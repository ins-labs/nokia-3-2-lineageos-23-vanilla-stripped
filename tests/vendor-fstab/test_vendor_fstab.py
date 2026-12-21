#!/usr/bin/env python3
"""A vendor fstab that could not be patched is a named failure, not a boot.

Why this exists: run 50871278620 could not obtain the vendor image by any of its three routes
(offline LP extract, in-guest dd then adb pull, fastboot fetch), logged
  warning: no patched vendor image; the vendor fstab is unchanged
and booted anyway. The image under test then formatted /data, failed at
`vdc cryptfs encryptFstab` with "Encryption failed" at 51.64s, lost init_user0, and init
rebooted into recovery at 58s. Twenty minutes of lane to reach a failure the harness already
knew about at flash time.

These checks pin the two halves of the fix: the unpatched case ends the pass with a distinct
HARNESS-VENDOR-FSTAB line and a non-zero exit, and the pull route no longer depends on a
guest-side temp path whose failure leaves no trace.
"""
import pathlib, re, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
RUNPASS = ROOT / "scripts" / "run-pass.sh"
TEXT = RUNPASS.read_text()

PASSES, FAILS = [], []

EXPECTED = ("HARNESS-VENDOR-FSTAB unpatched - the vendor image could not be obtained "
            "(extract/pull/fetch all failed); the image cannot encrypt and will die at ~58s")


def check(name, cond, detail=""):
    if cond:
        PASSES.append(name)
        print(f"PASS {name}")
    else:
        FAILS.append(f"{name}: {detail}")
        print(f"FAIL {name}: {detail}")


def run_unpatched():
    """Run the real vendor_fstab_unpatched block with stubs, the way run-pass.sh would."""
    m = re.search(r"vendor_fstab_unpatched\(\) \{.*?\n\}\n", TEXT, re.S)
    if not m:
        return None, "vendor_fstab_unpatched() not found in run-pass.sh"
    tmp = pathlib.Path(tempfile.mkdtemp())
    out = tmp / "out"
    out.mkdir()
    script = tmp / "t.sh"
    script.write_text(
        "set -uo pipefail\n"
        f'OUT="{out}"\n'
        'milestone() { printf "%s\\n" "$2" >> "$OUT/milestones.txt"; }\n'
        'die() { printf "FAIL: %s\\n" "$*" >> "$OUT/pass.out"; exit 1; }\n'
        + m.group(0)
        + "\nvendor_fstab_unpatched\n"
    )
    r = subprocess.run(["bash", str(script)], capture_output=True, text=True, timeout=60)
    po = out / "pass.out"
    return (r.returncode, po.read_text() if po.exists() else ""), None


def main():
    check("the unpatched branch no longer only warns",
          "no patched vendor image; the vendor fstab is unchanged" not in TEXT
          or "vendor_fstab_unpatched" in TEXT,
          "the warning is still the only thing that happens")

    res, err = run_unpatched()
    check("vendor_fstab_unpatched exists in run-pass.sh", res is not None, err)
    if res:
        rc, out = res
        check("unpatched vendor fstab exits non-zero", rc == 1, f"rc={rc}")
        check("unpatched vendor fstab names HARNESS-VENDOR-FSTAB",
              "FAIL: " + EXPECTED in out, out.strip()[-200:])
        check("unpatched vendor fstab does not borrow a stream-gate token",
              "HARNESS-STREAM-GATE" not in out, out.strip()[-200:])

    check("the patch step calls the named failure when no patched image exists",
          re.search(r"else\s*\n\s*vendor_fstab_unpatched\s*\n\s*fi", TEXT) is not None,
          "no else-branch call site found")

    check("the vendor pull streams from the device instead of a guest temp path",
          "exec-out dd if=/dev/block/mapper/vendor" in TEXT
          and re.search(r"adb[^\n]*/data/local/tmp/vendor\.img", TEXT) is None,
          "a command still writes /data/local/tmp/vendor.img")

    check("the pull checks the exit status before trusting the file",
          re.search(r"pull_rc=0.*?\|\| pull_rc=\$\?", TEXT, re.S) is not None,
          "no exit-status check around the pull")

    print(f"\nsummary checks={len(PASSES) + len(FAILS)} pass={len(PASSES)} fail={len(FAILS)}")
    for f in FAILS:
        print(f"  FAIL: {f}")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
