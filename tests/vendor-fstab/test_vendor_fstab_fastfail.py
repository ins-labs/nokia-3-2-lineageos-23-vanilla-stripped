#!/usr/bin/env python3
"""A vendor fstab that could not be patched is a named failure, not a boot.

Why this exists: run 50871278620 could not obtain the vendor image by any of its three routes
(offline LP extract, in-guest dd then adb pull, fastboot fetch), logged
  warning: no patched vendor image; the vendor fstab is unchanged
and booted anyway. The image under test then formatted /data, failed at
`vdc cryptfs encryptFstab` with "Encryption failed", lost init_user0, and init rebooted into
recovery. Twenty minutes of lane to reach a failure the harness already knew about at flash time.

These checks pin the gate half only, and they pin what the gate must NOT touch: main's on_term
trap (merged in #29) names the fail-fast line when fail-fast stops a pass, and an earlier
version of this fix deleted it and re-broke the defect it was written to fix.

The route reasons are read back from the milestones, so the FAIL cannot name a route whose
reason never reached the artifact.
"""
import pathlib, re, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
RUNPASS = ROOT / "scripts" / "run-pass.sh"
TEXT = RUNPASS.read_text()

PASSES, FAILS = [], []


def check(name, cond, detail=""):
    if cond:
        PASSES.append(name)
        print(f"PASS {name}")
    else:
        FAILS.append(f"{name}: {detail}")
        print(f"FAIL {name}: {detail}")


def run_unpatched(milestones):
    """Run the real vendor_fstab_unpatched block with stubs, the way run-pass.sh would."""
    m = re.search(r"vendor_fstab_unpatched\(\) \{.*?\n\}\n", TEXT, re.S)
    if not m:
        return None, "vendor_fstab_unpatched() not found in run-pass.sh"
    tmp = pathlib.Path(tempfile.mkdtemp())
    out = tmp / "out"
    out.mkdir()
    (out / "milestones.txt").write_text("".join(f"2026-12-21T19:10:17Z {n} detail\n" for n in milestones))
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
    ms = (out / "milestones.txt").read_text()
    return (r.returncode, po.read_text() if po.exists() else "", ms), None


def main():
    # --- what this fix must not touch: #29's on_term trap ---
    check("main's on_term is still defined", re.search(r"^on_term\(\) \{", TEXT, re.M) is not None,
          "on_term() is gone; that re-breaks #29")
    check("on_term still names the fail-fast line from fatal.txt",
          re.search(r"on_term\(\) \{.*?fatal\.txt.*?\n\}", TEXT, re.S) is not None,
          "on_term no longer reads $OUT/fatal.txt")
    check("the TERM trap still calls on_term", "trap on_term TERM" in TEXT,
          "the trap no longer calls on_term")
    check("no bare TERM trap hardcodes the stream-gate message",
          "trap 'die \"HARNESS-STREAM-GATE attempt stopped: a log stream ended mid-attempt"
          not in TEXT,
          "a bare trap re-introduces the unconditional stream-gate blame")

    # --- the gate itself ---
    check("vendor_fstab_unpatched() is defined",
          re.search(r"^vendor_fstab_unpatched\(\) \{", TEXT, re.M) is not None, "not defined")
    check("the unpatched case no longer only warns",
          'log "warning: no patched vendor image; the vendor fstab is unchanged"' not in TEXT,
          "the warning-only line is still there")
    check("the else of the patch step calls the gate",
          TEXT.count("vendor_fstab_unpatched\n") == 1,
          f"expected one bare call site, found {TEXT.count('vendor_fstab_unpatched')} mentions")
    m = re.search(r"vendor_fstab_unpatched\(\) \{.*?\n\}\n", TEXT, re.S)
    body = m.group(0) if m else ""
    check("the FAIL names HARNESS-VENDOR-FSTAB", "HARNESS-VENDOR-FSTAB unpatched" in body,
          "the die line does not carry the harness name")
    check("the die line does not hardcode a route list",
          "(extract/pull/fetch all failed)" not in body,
          "the die text still claims all three routes failed")
    check("the route reasons come from the milestones",
          "milestones.txt" in body and "vendor-(extract|pull|fetch)-failed" in body,
          "the function does not read the recorded route reasons back")

    # --- behaviour: it must name only the routes that recorded ---
    res, err = run_unpatched(["vendor-pull-failed"])
    if err:
        check("behaviour: one failed route is named", False, err)
        check("behaviour: unrecorded routes are not named", False, err)
    else:
        rc, pass_out, ms = res
        check("behaviour: one failed route is named",
              "vendor-pull-failed" in pass_out, f"die text: {pass_out!r}")
        check("behaviour: unrecorded routes are not named",
              "extract" not in pass_out and "fetch" not in pass_out, f"die text: {pass_out!r}")

    res2, err2 = run_unpatched(["vendor-extract-failed", "vendor-pull-failed", "vendor-fetch-failed"])
    if err2:
        check("behaviour: all three recorded routes are named", False, err2)
    else:
        rc2, pass_out2, ms2 = res2
        check("behaviour: all three recorded routes are named",
              all(r in pass_out2 for r in ("vendor-extract-failed", "vendor-pull-failed",
                                           "vendor-fetch-failed")), f"die text: {pass_out2!r}")

    check("bash -n clean: scripts/run-pass.sh",
          subprocess.run(["bash", "-n", str(RUNPASS)], capture_output=True).returncode == 0,
          "bash -n failed")

    print(f"\nsummary checks={len(PASSES)+len(FAILS)} pass={len(PASSES)} fail={len(FAILS)}")
    if FAILS:
        print("\nFAILURES:")
        for f in FAILS:
            print("  FAIL:", f)
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
