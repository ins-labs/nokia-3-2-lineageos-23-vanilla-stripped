#!/usr/bin/env python3
"""The party probe and its check, run against SHIMS - and this test says so in its own output.

C11 asks for the log agent's party separation to be proven, not recorded. What a real lane has to
prove is: useradd creates a dedicated unprivileged user, sudo runs the probe body as that uid, and
the filesystem then refuses the write it should. NONE OF THAT IS PROVED HERE: this sandbox runs as
an unprivileged user with no sudo, so `useradd` fails and no second uid exists. What this test does
prove is the part that does not need root - that the probe records what the process it started
reports, that every line reaches the lane's log, and that the check binds the uid the write was
refused for to the uid the agent reports, refusing when they are one party.

Cases:
  shimmed-holds      the probe runs (under a shimmed sudo/id) as uid 1001 -> verdict OK, the check
                     passes, and every record line is in the lane's log
  shimmed-same-party the shim reports the lane's own uid -> the probe still writes as it should, and
                     the CHECK refuses PARTY-SAME-UID: the separation is what is judged, not the
                     probe's own opinion of itself

usage: python3 tests/c11-party/test_c11_party.py
exit 0 when every case passes, 1 when one does not.
"""
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
PROBE = ROOT / "scripts" / "party-probe.sh"
CHECK = ROOT / "checks" / "check_c11_party.py"

SHIM_SUDO = """#!/bin/sh
[ "$1" = "-n" ] && shift
case "$1" in
  -u) shift; shift; [ "$1" = "--" ] && shift
      FAKE_UID="${SHIM_UID:-1001}"; FAKE_USER=logagent; export FAKE_UID FAKE_USER
      exec "$@" ;;
  *)  exit 0 ;;
esac
"""
SHIM_ID = """#!/bin/sh
# answers for the shimmed log agent user, and for nothing else: `id -u logagent` is how the probe
# asks whether the user exists
if [ "${2:-}" = "logagent" ] || [ -n "${FAKE_UID:-}" ]; then
  case "$1" in
    -u) echo "${FAKE_UID:-${SHIM_UID:-1001}}" ;;
    -un) echo "${FAKE_USER:-logagent}" ;;
    *) echo "${FAKE_UID:-${SHIM_UID:-1001}}" ;;
  esac
  exit 0
fi
exec /usr/bin/id "$@"
"""
SHIM_USERADD = """#!/bin/sh
exit 0
"""


def run(shim_uid):
    lane = pathlib.Path(tempfile.mkdtemp())
    bin_dir = lane / "bin"
    bin_dir.mkdir()
    for name, body in (("sudo", SHIM_SUDO), ("id", SHIM_ID), ("useradd", SHIM_USERADD), ("chown", SHIM_USERADD)):
        path = bin_dir / name
        path.write_text(body)
        path.chmod(0o755)
    out = lane / "out"
    out.mkdir()
    env = dict(os.environ, PATH=f"{bin_dir}:/usr/bin:/bin", SHIM_UID=str(shim_uid))
    proc = subprocess.run(["bash", str(PROBE), str(out)], capture_output=True, text=True, env=env, timeout=120)
    record = (out / "party-probe.txt").read_text() if (out / "party-probe.txt").exists() else ""
    log = (out / "milestones.txt").read_text() if (out / "milestones.txt").exists() else ""
    (out / "party-agent.txt").write_text(
        f"2026-12-22T09:00:05Z HARNESS-PARTY-AGENT uid={shim_uid} user=logagent run=test\n")
    verdict = subprocess.run([sys.executable, str(CHECK), str(out)], capture_output=True, text=True)
    return proc, record, log, verdict


def stranger_uid():
    """A uid that is not this process's own, derived instead of assumed.

    The case needs exactly one property: a uid that is not us, so that the probe is a stranger
    and the check has two parties to bind. A hardcoded 1001 was false on the hosted runner, where
    uid 1001 IS the runner user, so the "stranger" was the lane itself and the case stopped
    testing the property it claims. The candidates below are walked until one differs from
    os.getuid(); with three candidates and one uid, at least one always differs, so this cannot
    fail and cannot turn into a skip. 65534 is nobody on every Linux these lanes run on.
    """
    for candidate in (65534, 4242, 31337):
        if candidate != os.getuid():
            return candidate
    raise AssertionError("every candidate stranger uid equals this process's own uid")


def case_shimmed_holds():
    proc, record, log, verdict = run(stranger_uid())
    assert "verdict=OK" in record, f"probe did not record OK (rc={proc.returncode}): {record or proc.stderr[-400:]}"
    for line in record.splitlines():
        if line.strip():
            assert line in log, f"record line not in the lane's log: {line}"
    assert verdict.returncode == 0, f"check refused a good record: {verdict.stdout}"


def case_shimmed_same_party():
    proc, record, log, verdict = run(os.getuid())
    assert "verdict=OK" in record, f"the probe's own verdict is not OK: {record or proc.stderr[-400:]}"
    assert verdict.returncode == 1, f"check accepted one party: {verdict.stdout}"
    assert "PARTY-SAME-UID" in verdict.stdout, verdict.stdout


def main():
    print("NOTE: useradd and the real sudo/setuid path are NOT proved here (no root in this sandbox);")
    print("      a lane must prove those. What follows is proved against shims.")
    failures = 0
    for name, fn in (("shimmed-holds", case_shimmed_holds), ("shimmed-same-party", case_shimmed_same_party)):
        try:
            fn()
            print(f"  {name}: ok")
        except AssertionError as exc:
            failures += 1
            print(f"  {name}: FAIL {exc}")
    print(f"{2 - failures}/2 cases pass (shimmed)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
