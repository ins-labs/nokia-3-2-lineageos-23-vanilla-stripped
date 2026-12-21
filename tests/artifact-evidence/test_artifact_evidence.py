#!/usr/bin/env python3
"""The evidence that explains a FAIL survives the FAIL.

Why this exists: run 50871278620 ended with
  FAIL: HARNESS-STREAM-GATE attempt stopped: a log stream ended mid-attempt; see stream-gate.log
and its artifact had no stream-gate.log to see. Three separate holes made that possible:
  - stream-gate.sh wrote stream-gate.log only in `watch` mode, so the host and guest one-shot
    checks that actually decide the gate left no file behind for the upload to find;
  - the line that really stopped the pass was in fatal.txt, written by fail-fast.sh, and fatal.txt
    was not in the pass artifact's path list, so the fatal line survived only as a milestone;
  - the TERM trap blamed the stream gate unconditionally, even when fail-fast.sh was the sender.
These checks pin all three: the artifact list names the files, the gate writes its decision to the
log in every mode, the trap quotes the fatal line when there is one, and fail-fast.sh still writes
fatal.txt and terminates its target.
"""
import pathlib, re, subprocess, sys, tempfile, time

ROOT = pathlib.Path(__file__).resolve().parents[2]
GATE = ROOT / "scripts" / "stream-gate.sh"
RUNPASS = ROOT / "scripts" / "run-pass.sh"
FAILFAST = ROOT / "scripts" / "fail-fast.sh"
WORKFLOW = ROOT / ".github" / "workflows" / "harness.yml"

PASSES = []
FAILS = []


def check(name, cond, detail=""):
    if cond:
        PASSES.append(name)
        print(f"PASS {name}")
    else:
        FAILS.append(f"{name}: {detail}")
        print(f"FAIL {name}: {detail}")


def artifact_paths():
    text = WORKFLOW.read_text()
    start = text.index("name: pass-${{ matrix.variant }}")
    end = text.index("- uses:", start)
    return text[start:end]


def tmpout():
    tmp = pathlib.Path(tempfile.mkdtemp())
    out = tmp / "out"
    out.mkdir()
    return tmp, out


def run(cmd, cwd=None, timeout=120):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)


def gate_guest(marker):
    tmp, out = tmpout()
    body = "01-01 00:01:00.000   576   576 F libc    : Fatal signal 6\n"
    if marker:
        body = ("HARNESS-LIVE-LOGCAT ---- stream start uptime=305 boot_completed=1 mode=filtered ----\n" + body)
    (out / "hvc-console.log").write_text(body)
    r = run(["bash", str(GATE), "guest", str(out), "0"])
    log = (out / "stream-gate.log")
    return r, log


def gate_host():
    tmp, out = tmpout()
    (out / "serial.log").write_text("[    0.000000][    T0] Booting Linux\n")
    (out / "hvc-console.log").write_text("")
    (out / "qemu.pid").write_text("999999\n")
    (out / "qemu-host.log").write_text("")
    r = run(["bash", str(GATE), "host", str(out), "0"])
    return r, (out / "stream-gate.log")


def trap_message(fatal_line):
    text = RUNPASS.read_text()
    m = re.search(r"on_term\(\) \{.*?\n\}\ntrap on_term TERM\n", text, re.S)
    if not m:
        return None, "on_term block not found in run-pass.sh"
    tmp, out = tmpout()
    if fatal_line is not None:
        (out / "fatal.txt").write_text(fatal_line + "\n")
    script = tmp / "trap.sh"
    script.write_text(
        "set -uo pipefail\n"
        f'OUT="{out}"\n'
        'log() { printf "%s %s\\n" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*" >> "$OUT/run.log"; }\n'
        'die() { log "FAIL: $*"; exit 1; }\n'
        + m.group(0).replace("trap on_term TERM", "trap on_term TERM\nkill -TERM $$\nsleep 2")
        + "\n"
    )
    run(["bash", str(script)])
    logp = out / "run.log"
    return (logp.read_text() if logp.exists() else ""), None


def failfast_writes_fatal():
    tmp, out = tmpout()
    (out / "live-state").mkdir()
    serial = out / "serial.log"
    serial.write_text("[   51.641963][    T1] init: [libfs_mgr] Encryption failed\n")
    victim = subprocess.Popen(["sleep", "60"])
    proc = subprocess.Popen(
        ["bash", str(FAILFAST), str(out), str(serial), str(victim.pid)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    fatal = out / "fatal.txt"
    deadline = time.time() + 20
    while time.time() < deadline and not fatal.exists():
        time.sleep(0.5)
    rc = None
    try:
        rc = proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
    alive = victim.poll() is None
    victim.kill()
    return fatal, rc, alive


def main():
    paths = artifact_paths()
    for name in ("stream-gate.log", "stream-gate.state", "stream-gate-watch.log",
                 "fatal.txt", "fail-fast.log"):
        check(f"artifact list carries {name}", name in paths,
              f"{name} missing from the pass artifact path list")

    r, log = gate_guest(marker=False)
    check("guest gate with no start marker exits 1", r.returncode == 1, f"rc={r.returncode}")
    check("guest gate failure writes stream-gate.log", log.exists() and log.stat().st_size > 0,
          "stream-gate.log missing or empty")
    check("guest gate log names the reason",
          log.exists() and "guest=dead" in log.read_text() and "starts=0" in log.read_text(),
          log.read_text() if log.exists() else "no log")

    r, log = gate_guest(marker=True)
    check("guest gate with a start marker exits 0", r.returncode == 0, f"rc={r.returncode}")
    check("guest gate pass writes stream-gate.log",
          log.exists() and "guest=live" in log.read_text(),
          log.read_text() if log.exists() else "no log")

    r, log = gate_host()
    check("host gate with a dead qemu exits 1", r.returncode == 1, f"rc={r.returncode}")
    check("host gate failure writes stream-gate.log",
          log.exists() and "host=dead" in log.read_text(),
          log.read_text() if log.exists() else "no log")

    text, err = trap_message("[   51.641963][    T1] init: [libfs_mgr] Encryption failed")
    check("TERM trap quotes the fatal line when fatal.txt exists",
          text is not None and "Encryption failed" in text,
          err or (text or "")[-300:])

    text, err = trap_message(None)
    check("TERM trap keeps the stream-gate wording when there is no fatal.txt",
          text is not None and "log stream ended mid-attempt" in text,
          err or (text or "")[-300:])

    fatal, rc, alive = failfast_writes_fatal()
    check("fail-fast.sh writes fatal.txt on a fatal line",
          fatal.exists() and "Encryption failed" in fatal.read_text(),
          "fatal.txt missing" if not fatal.exists() else fatal.read_text())
    check("fail-fast.sh terminates its target", not alive, "target still running")
    check("fail-fast.sh exits after matching", rc == 0, f"rc={rc}")

    print(f"\nsummary checks={len(PASSES) + len(FAILS)} pass={len(PASSES)} fail={len(FAILS)}")
    for f in FAILS:
        print(f"  FAIL: {f}")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
