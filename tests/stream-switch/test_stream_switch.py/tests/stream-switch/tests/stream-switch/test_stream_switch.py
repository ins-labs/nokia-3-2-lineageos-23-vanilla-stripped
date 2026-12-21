#!/usr/bin/env python3
"""A planned switch to the full stream must not read as the stream ending.

harness-live-logcat.sh streams a filtered tail of logcat until the guest boots, then takes over
with the full stream. Until this change that switch was announced with the same line a dead
stream uses, `HARNESS-LIVE-LOGCAT ---- stream ended uptime=N, restarting ----`, and
stream-gate.sh treats any end marker after its gate passed as a hard stop and kills the pass. So
the planned switch killed the lane at the moment its guest came up: run 50823068070 has the end
marker at uptime=330 (hvc-console.log line 1196), the full stream's start at line 1197, and the
hardstop at 14:49:35Z with starts=2 ends=1; run 50810873822 died the same way with starts=1
ends=1.

Nothing here is decided by looking for a marker name. The writer's own loop produces the
sequences (a fake logcat, a fake getprop, and a fifo in place of /dev/hvc1), and the verdict is
what the real stream-gate.sh does to a stand-in pass:

  1. what the writer really emits at its switch, appended while the watcher is armed: the pass
     must survive. With the old writer this sequence carries an end marker at the switch and the
     pass dies here, which is the defect;
  2. the same sequence with the switch line replaced by the writer's real-end line: the pass must
     die. This is the control that makes case 1 discriminating rather than a check on a name;
  3. the writer's real end (logcat died before the guest booted), appended the same way: the pass
     must die, because a gate that stops on a real gap is right.

usage: python3 tests/stream-switch/test_stream_switch.py
"""
import os
import pathlib
import shutil
import signal
import subprocess
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[2]
WRITER = ROOT / "scripts/harness-vendor/harness-live-logcat.sh"
GATE = ROOT / "scripts/stream-gate.sh"

START = "HARNESS-LIVE-LOGCAT ---- stream start"
SWITCH = "HARNESS-LIVE-LOGCAT ---- stream switch"
ENDED = "HARNESS-LIVE-LOGCAT ---- stream ended"
# Long enough for a filtered pass, the switch, the pause the writer takes between passes, and
# the full pass behind it.
WINDOW = 7.0


def shims(tmp, boots):
    """A logcat that prints 260 matching lines and exits, and a getprop that reports boot completed
    once the guest has booted. With `boots`, the guest comes up 190 lines into the pass, which is
    what the writer's 200-line re-check is for; without it the guest never boots and the stream
    dies instead."""
    tmp.mkdir(parents=True, exist_ok=True)
    bindir = tmp / "bin"
    bindir.mkdir()
    flag = tmp / "booted.flag"
    logcat = bindir / "logcat"
    logcat.write_text(
        "#!/bin/sh\n"
        "# The -f call is the full-log writer and takes no part in the console stream.\n"
        'case " $* " in *" -f "*) exit 0 ;; esac\n'
        "i=0\n"
        'while [ "$i" -lt 260 ]; do\n'
        '  i=$((i + 1))\n'
        f'  [ "$i" -eq 190 ] && [ {int(boots)} -eq 1 ] && : > {flag}\n'
        '  echo "12-21 20:00:00.000 1234 1234 I SystemServer: boot line $i"\n'
        "done\n"
    )
    logcat.chmod(0o755)
    getprop = bindir / "getprop"
    getprop.write_text(
        "#!/bin/sh\n"
        f"[ -f {flag} ] && echo 1\n"
        "exit 0\n"
    )
    getprop.chmod(0o755)
    return bindir


def run_writer(tmp, boots):
    """Run the real writer loop for one window and return the console it produced."""
    bindir = shims(tmp, boots)
    fifo = tmp / "hvc"
    os.mkfifo(fifo)
    console = tmp / "console.log"
    console.write_text("")
    # The device's console is a character device, so every pass appends and the writer opens it
    # again for each marker. A fifo plus this reader keeps that behaviour on a plain file instead
    # of letting each pass truncate the record; the reader reopens after each pass's close
    # instead of exiting at the first end of file.
    reader = subprocess.Popen(["sh", "-c", 'while :; do cat "$1" >> "$2" 2>/dev/null; done',
                               "sh", str(fifo), str(console)],
                              start_new_session=True, stderr=subprocess.DEVNULL)
    env = dict(os.environ,
               PATH=str(bindir) + ":" + os.environ["PATH"],
               HARNESS_HVC=str(fifo),
               HARNESS_LOGCAT=str(bindir / "logcat"),
               HARNESS_GREP="grep")
    writer = subprocess.Popen(["sh", str(WRITER)], env=env, start_new_session=True,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        time.sleep(WINDOW)
    finally:
        for proc in (writer, reader):
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.wait()
    lines = console.read_text(errors="replace").splitlines()
    if not lines:
        raise AssertionError(f"the writer printed nothing in {WINDOW}s")
    return lines


def first(lines, prefix, begin=0):
    return next((i for i in range(begin, len(lines)) if lines[i].startswith(prefix)), None)


def first_closing(lines, begin):
    """The writer's own closing marker for a pass: a switch or an end."""
    return next((i for i in range(begin, len(lines))
                 if lines[i].startswith(SWITCH) or lines[i].startswith(ENDED)), None)


def arm(out, prefix):
    """An outdir whose console shows the filtered stream live, and a pass to protect."""
    out.mkdir()
    (out / "hvc-console.log").write_text("\n".join(prefix) + "\n")
    return subprocess.Popen(["sleep", "120"])


def append(out, lines):
    with (out / "hvc-console.log").open("a") as log:
        log.write("\n".join(lines) + "\n")


def gate(out, pass_pid):
    return subprocess.Popen(["bash", str(GATE), "watch", str(out), str(pass_pid)],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def gate_log(out):
    p = out / "stream-gate.log"
    return p.read_text(errors="replace") if p.exists() else ""


def watch(tmp, name, prefix, tail, dies):
    """Arm the watcher on `prefix`, append `tail` under it, and report what happened to the pass."""
    out = tmp / name
    pass_proc = arm(out, prefix)
    watcher = gate(out, pass_proc.pid)
    try:
        time.sleep(1.5)
        append(out, tail)
        deadline = time.time() + 16
        while time.time() < deadline:
            if pass_proc.poll() is not None:
                break
            time.sleep(0.5)
        survived = pass_proc.poll() is None
        hardstop = "HARNESS-STREAM-HARDSTOP" in gate_log(out)
        if dies and survived:
            raise AssertionError(f"{name}: the pass survived a sequence that ends the guest "
                                 f"stream; stream-gate.log={gate_log(out)!r}")
        if not dies and not survived:
            raise AssertionError(f"{name}: the pass was killed by what the writer emits at a "
                                 f"planned switch ({tail[0]!r}); "
                                 f"stream-gate.log={gate_log(out)!r}")
        if not dies and hardstop:
            raise AssertionError(f"{name}: a hardstop was recorded for a planned switch")
        if dies and not hardstop:
            raise AssertionError(f"{name}: the pass died but no hardstop was recorded")
        return out
    finally:
        watcher.kill()
        watcher.wait()
        pass_proc.kill()
        pass_proc.wait()


def main():
    tmp = pathlib.Path(tempfile.mkdtemp())
    try:
        switched = run_writer(tmp / "switch", boots=True)
        died = run_writer(tmp / "died", boots=False)

        st0 = first(switched, START)
        mk = first_closing(switched, st0 + 1) if st0 is not None else None
        if mk is None:
            raise AssertionError(f"the writer never closed its first pass: {switched[:3]}")
        prefix = switched[:mk]
        marker = switched[mk]
        # The next pass: a start marker saying mode=full, then the full log behind it.
        rest = switched[mk + 1:]
        st = first(rest, START)
        if st is None or "mode=full" not in rest[st]:
            raise AssertionError(f"the writer did not start the full stream after its switch: {rest[:2]}")
        after = first_closing(rest, st + 1)
        full = rest[st:after if after is not None else len(rest)]

        end = first(died, ENDED)
        if end is None:
            raise AssertionError(f"the writer never ended a dead stream: {died[-3:]}")
        ended = died[end]
        if any(line.startswith(SWITCH) for line in died):
            raise AssertionError("the writer printed a switch marker where logcat died")

        print(f"writer: what it emits at a planned switch: {marker!r}")
        print(f"writer: what it emits when the stream dies: {ended!r}")

        out = watch(tmp, "planned-switch", prefix, [marker] + full, dies=False)
        guest = subprocess.run(["bash", str(GATE), "guest", str(out)],
                               capture_output=True, text=True)
        if guest.returncode != 0 or "starts=2 ends=0" not in guest.stdout:
            raise AssertionError(f"the gate's own guest check disagrees: {guest.stdout.strip()!r}")
        print(f"ok planned switch: the pass survived, {guest.stdout.strip()!r}")

        watch(tmp, "end-wording", prefix, [ended] + full, dies=True)
        print("ok the same sequence with the writer's end wording: the pass was killed")

        watch(tmp, "real-end", prefix, [ended], dies=True)
        print("ok a real end with no start after it: the pass was killed")

        print("stream-switch: all checks passed")
        return 0
    except AssertionError as exc:
        print(f"FAIL {exc}")
        return 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
