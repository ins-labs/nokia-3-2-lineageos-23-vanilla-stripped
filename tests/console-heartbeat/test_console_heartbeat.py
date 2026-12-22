#!/usr/bin/env python3
"""The lane console posts events, not heartbeats, unless a lane asks for heartbeats.

Why this exists: every console-stream.sh message goes to a human-facing channel that wakes an
agent, and the heartbeat fired at most once every 60 seconds carrying the guest clock and the last
init line. A 60-minute lane therefore cost sixty wakes for sixty lines that carried nothing
actionable, while the lines worth waking for - boot_completed, flash-done, FAIL, ERROR, the guest
HARNESS-WIN markers - are posted by the event paths and were lost in the noise.

So the heartbeat is gated on CONSOLE_HEARTBEAT=1 and off by default. These run the real
console-stream.sh with a shimmed curl, and assert on what it actually posted: with the variable
unset a lane event still goes out and no heartbeat does, and with it set the heartbeat comes back.
"""
import os, pathlib, subprocess, sys, tempfile, time

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "console-stream.sh"

CURL_SHIM = """#!/bin/sh
printf '%s\\n' "$*" >> "$CURLLOG"
out=""; prev=""
for a in "$@"; do
  [ "$prev" = "-o" ] && out="$a"
  [ "$prev" = "--data-binary" ] && cat "${a#@}" >> "$CURLLOG" 2>/dev/null && printf '\\n' >> "$CURLLOG"
  prev="$a"
done
[ -n "$out" ] && printf '%s' '{"ok":true,"ts":"1700000000.000100","permalink":"http://example.invalid/x"}' > "$out"
printf '200'
"""


def run(heartbeat=None):
    tmp = pathlib.Path(tempfile.mkdtemp())
    out = tmp / "out"
    (out / "live-state").mkdir(parents=True)
    (out / "serial.log").write_text(
        "[    0.000000][    T0] Booting Linux on physical CPU 0x0000000000\n"
        "[  305.570238][    T1] init: processing action (sys.boot_completed=1) from (/system/etc/init/hw/init.rc:1298)\n"
        "[  305.648627][    T1] init: Command 'exec - system system -- /bin/rm -rf /data/per_boot' action=sys.boot_completed=1\n"
        "[  306.100000][  T274] type=1400 audit: ERROR something the lane should post\n"
    )
    binp = tmp / "bin"
    binp.mkdir()
    (binp / "curl").write_text(CURL_SHIM)
    (binp / "curl").chmod(0o755)
    curllog = tmp / "curl.log"
    curllog.write_text("")
    env = dict(os.environ,
               PATH=str(binp) + os.pathsep + os.environ.get("PATH", ""),
               CURLLOG=str(curllog),
               SLACK_BOT_TOKEN="test-token",
               WAKE_KEY="test-key",
               WAKE_LOG_URL="http://example.invalid/log")
    env.pop("SLACK_WEBHOOK_URL", None)
    env.pop("CONSOLE_HEARTBEAT", None)
    if heartbeat is not None:
        env["CONSOLE_HEARTBEAT"] = heartbeat
    proc = subprocess.Popen(["bash", str(SCRIPT), str(out), "999", "test"],
                            env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    # One loop pass is enough: it reads the serial log, posts its events, then decides on the
    # heartbeat before the 5s sleep.
    time.sleep(4)
    (out / "live-state" / "stop-console-stream").write_text("")
    try:
        proc.wait(timeout=20)
    except subprocess.TimeoutExpired:
        proc.kill()
    return curllog.read_text(), out, tmp


def main():
    fails = 0

    def check(name, ok, detail=""):
        nonlocal fails
        print(("PASS " if ok else "FAIL ") + name + (f": {detail}" if detail else ""))
        if not ok:
            fails += 1

    # 1. Default: the lane events still go out, the heartbeat does not.
    log, out, tmp = run()
    check("default: the stream-open line is posted", '"text": "run 999 | stream open' in log,
          log[-300:])
    check("default: an event from the serial log is posted",
          '"text": "run 999 | ERROR | serial | ' in log, log[-300:])
    check("default: no heartbeat is posted", "heartbeat |" not in log, log[-300:])
    check("default: the loop still ran to the stop file",
          (out / "console-stream.log").exists(), str(out))

    # 2. CONSOLE_HEARTBEAT=1: the old behaviour, a heartbeat is posted.
    log, out, tmp = run(heartbeat="1")
    check("CONSOLE_HEARTBEAT=1: a heartbeat is posted", "heartbeat | guest t=" in log, log[-300:])
    check("CONSOLE_HEARTBEAT=1: the events are still posted", "stream open" in log, log[-300:])

    print("")
    print(f"console-heartbeat: {fails} failing")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
