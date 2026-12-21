#!/usr/bin/env python3
"""The unlock field reports a state or the word unavailable, never an error string.

Why this exists: run 50829786045 printed 18 HARNESS-WIN-PROBE lines and every one of them carried
  user_unlocked=Unknown command: is-user-unlocked
because the probe asked `cmd user is-user-unlocked 0`, which this image does not implement. By
attempt=18 the answer was "cmd: Can't find service: user". A field that reads like a measurement
and contains an error message is worse than a missing field: it survives into a record and gets
quoted as a state.

The fix reads the state from `dumpsys user`, which reports it per user as
  State: RUNNING_UNLOCKED
and prints `unavailable` when the image answers nothing usable. The test pins the vocabulary
(unlocked, locked, unavailable) and pins that no error text can reach the field.
"""
import pathlib, re, subprocess, sys, tempfile, os, stat

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "harness-vendor" / "harness-win.sh"
TEXT = SCRIPT.read_text()

PASSES, FAILS = [], []


def check(name, cond, detail=""):
    if cond:
        PASSES.append(name)
        print(f"PASS {name}")
    else:
        FAILS.append(f"{name}: {detail}")
        print(f"FAIL {name}: {detail}")


def extract_function(name):
    try:
        start = TEXT.index(f"{name}() {{")
    except ValueError:
        return None
    end = TEXT.index("\n}\n", start) + 3
    return TEXT[start:end]


def run_with_dumpsys(dumpsys_output, rc=0):
    fn = extract_function("user_unlock_state")
    if fn is None:
        return None, "user_unlock_state() not found in harness-win.sh"
    tmp = pathlib.Path(tempfile.mkdtemp())
    binp = tmp / "bin"; binp.mkdir()
    stub = binp / "dumpsys"
    stub.write_text("#!/bin/sh\ncat <<'OUT'\n" + dumpsys_output + "\nOUT\nexit %d\n" % rc)
    stub.chmod(stub.stat().st_mode | stat.S_IEXEC)
    script = tmp / "t.sh"
    script.write_text("#!/bin/bash\nset -uo pipefail\n" + fn + "\nuser_unlock_state\n")
    env = dict(os.environ, PATH=f"{binp}:{os.environ['PATH']}")
    r = subprocess.run(["bash", str(script)], capture_output=True, text=True, timeout=60, env=env)
    return r.stdout.strip(), None


def main():
    fn = extract_function("user_unlock_state")
    check("the unlock state has its own function", fn is not None,
          "user_unlock_state() is not in harness-win.sh")

    code = "\n".join(l for l in TEXT.splitlines() if not l.lstrip().startswith("#"))
    check("the probe no longer asks for a command this image lacks",
          "cmd user is-user-unlocked" not in code,
          "harness-win.sh still calls `cmd user is-user-unlocked` in code")
    check("the probe field is the function's output, not a raw command capture",
          re.search(r"probe_unlock=\$\(user_unlock_state\)", TEXT) is not None,
          "probe_unlock is not set from user_unlock_state")

    cases = [
        ("a running unlocked user reads unlocked",
         "Users:\n  UserInfo{0:Owner:c13} running\n    State: RUNNING_UNLOCKED\n", 0, "unlocked"),
        ("a running locked user reads locked",
         "Users:\n  UserInfo{0:Owner:c13} running\n    State: RUNNING_LOCKED\n", 0, "locked"),
        ("a locked-by-fingerprint user reads locked",
         "    State: RUNNING_LOCKED_BY_FINGERPRINT\n", 0, "locked"),
        ("no output at all reads unavailable",
         "", 1, "unavailable"),
        ("an unsupported command reads unavailable and is not echoed",
         "Unknown command: is-user-unlocked", 0, "unavailable"),
        ("a missing service reads unavailable and is not echoed",
         "cmd: Can't find service: user", 0, "unavailable"),
    ]
    for name, out, rc, want in cases:
        got, err = run_with_dumpsys(out, rc)
        if err:
            check(name, False, err)
            continue
        check(name, got == want, f"got {got!r}, wanted {want!r}")

    check("bash -n clean: scripts/harness-vendor/harness-win.sh",
          subprocess.run(["bash", "-n", str(SCRIPT)], capture_output=True).returncode == 0,
          "bash -n failed")

    print(f"\nsummary checks={len(PASSES)+len(FAILS)} pass={len(PASSES)} fail={len(FAILS)}")
    if FAILS:
        print("\nFAILURES:")
        for f in FAILS:
            print("  FAIL:", f)
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
