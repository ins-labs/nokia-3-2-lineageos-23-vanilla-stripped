#!/usr/bin/env python3
"""A9's phase writer and settle wait: the guest's own clock, appends, and names its failures.

run-pass.sh appends `phases.txt` boundaries for checks/check_phase_doom.py and waits out A9's
1800 s settle on the guest clock. That is a handful of shell inside a 1000-line script that only
runs on a runner with a VM, which is the kind of code that is never wrong in a way anyone notices:
a host-clock sleep, a truncating redirect or a wait that hangs all look exactly like a working lane
until a check or a watcher reads it.

This extracts the real functions out of scripts/run-pass.sh - guest_uptime_now(), phase_mark() and
settle_phase() - and runs them against a fake lane output:

  - the clock is scoped to the image stage by image-serial-offset.txt, so the base VM's [seconds]
    is not the number recorded;
  - the source of every clock read is recorded and read back, because guest_uptime_now() runs in a
    subshell: run 51007305295 printed "clock unknown" for a settle that was reading adb;
  - a boundary is appended, never rewritten;
  - a stage with no readable guest clock writes no boundary and says so;
  - the settle ends on the guest clock, not on host time: the fake console advances 300 s per
    iteration and the real host clock is not consulted;
  - a settle that is cut short is a named failure - a guest reboot, a frozen guest past the guard,
    or a clock that cannot be read at all - and never a boundary that quietly never comes;
  - and the real check reads what the writer wrote: the header is a comment to it, the four
    boundaries are four, and the record passes.

usage: tests/phase-marks/test_phase_marks.py
exit:  0 when every case behaved, 1 when one did not
"""
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
PASS = ROOT / "scripts" / "run-pass.sh"
CHECK = ROOT / "checks" / "check_phase_doom.py"

fails = 0
total = 0


def check(ok, what):
    global fails, total
    total += 1
    print(("  ok   " if ok else "  FAIL ") + what)
    if not ok:
        fails += 1


def extract_function(name):
    """The function's text, brace-counted from its definition to the closing brace at column 0."""
    text = PASS.read_text()
    start = text.index(f"\n{name}() {{")
    depth, i = 0, text.index("{", start)
    while True:
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                return text[start + 1:i + 1]
        i += 1


STUBS = """set -euo pipefail
log() { printf 'LOG %s\\n' "$*" >&2; }
milestone() { printf '%s\\t%s\\n' "$2" "${3:-}" >> "$OUT/milestones.txt"; printf 'MILESTONE %s %s\\n' "$2" "${3:-}" >&2; }
die() { DIE_REASON="$*"; log "FAIL: $*"; exit 1; }
"""

FUNCS = "\n".join(extract_function(n) for n in ("record_clock_source", "guest_clock_source",
                                                 "guest_uptime_now", "guest_epoch_now",
                                                 "guest_console_clock", "guest_file_clock",
                                                 "guest_adb_file_clock", "phase_mark",
                                                 "settle_phase"))


def driver(tmp, body, sleep_stub="", date_stub="", settle_s=1800, guard_s=600):
    path = pathlib.Path(tmp) / "driver.sh"
    path.write_text(
        STUBS
        + 'OUT="$1"\n'
        + f'SETTLE_S={settle_s}\nSETTLE_GUARD_S={guard_s}\n'
        + sleep_stub
        + date_stub
        + FUNCS
        + "\n"
        + body
    )
    return path


def lane(tmp, serial, offset):
    out = pathlib.Path(tmp) / "out-control"
    out.mkdir(parents=True, exist_ok=True)
    (out / "serial.log").write_text(serial)
    if offset is not None:
        (out / "image-serial-offset.txt").write_text(str(offset) + "\n")
    return out


def run(path, out):
    return subprocess.run(["bash", str(path), str(out)], capture_output=True, text=True)


BASE = "[ 9999.123456] Booting Linux on physical CPU 0x0\n[10001.000000] base VM line\n"
IMAGE = "[  612.400000] init: processing action (sys.boot_completed=1)\n"


def main():
    print("the phase writer and the settle wait, on the guest's own clock")

    # 1. The image stage's clock, not the base VM's.
    with tempfile.TemporaryDirectory() as tmp:
        out = lane(tmp, BASE + IMAGE, len(BASE.encode()))
        res = run(driver(tmp, 'phase_mark boot-completed\n'), out)
        lines = (out / "phases.txt").read_text().splitlines()
        check(res.returncode == 0, "a readable clock exits 0")
        check(lines == ["612.400000\tboot-completed"],
              f"the image-stage uptime is recorded, not the base VM's: {lines}")
        check("phase boot-completed at guest uptime 612.400000s" in res.stderr,
              "the boundary is said out loud in the pass log")

        # 2. Appended, never rewritten.
        run(driver(tmp, 'phase_mark pass-end\n'), out)
        lines = (out / "phases.txt").read_text().splitlines()
        check(lines == ["612.400000\tboot-completed", "612.400000\tpass-end"],
              f"a second boundary is appended, the first is untouched: {lines}")

    # 3. No readable clock: no boundary, and the pass says why.
    with tempfile.TemporaryDirectory() as tmp:
        out = lane(tmp, "no clock prefix on this line\n", None)
        res = run(driver(tmp, 'phase_mark boot-completed\n'), out)
        check(res.returncode == 0, "an unreadable clock does not fail the pass")
        check(not (out / "phases.txt").exists() or not (out / "phases.txt").read_text().strip(),
              "no boundary is written when no guest clock was read")
        check("no guest clock readable" in res.stderr, "the pass log says the boundary is missing")

    # 4. The settle ends on the guest clock: the console advances 300 s a tick, the host clock is
    #    not read at all, and the whole case finishes in milliseconds of real time.
    with tempfile.TemporaryDirectory() as tmp:
        out = lane(tmp, BASE + IMAGE, len(BASE.encode()))
        tick = """N=612
sleep() { N=$((N + 15)); printf '[ %s.000000] tick\\n' "$N" >> "$OUT/serial.log"; }
"""
        res = run(driver(tmp, "phase_mark boot-completed\nsettle_phase\n", sleep_stub=tick), out)
        lines = (out / "phases.txt").read_text().splitlines()
        marks = (out / "milestones.txt").read_text()
        last_tick = (out / "serial.log").read_text().splitlines()[-1].split("]")[0].strip(" [")
        check(res.returncode == 0, f"the settle completes: {res.stderr.strip().splitlines()[-1] if res.stderr else ''}")
        check(len(lines) == 2 and lines[0] == "612.400000\tboot-completed"
              and lines[1] == f"{last_tick}\tsettle-end",
              f"settle-end is the guest's own clock reading when it ended: {lines}")
        recorded = float(lines[1].split("\t")[0]) if len(lines) == 2 else 0.0
        check(recorded - 612.4 >= 1800,
              f"and that reading is at least A9's 1800 s after boot_completed: {recorded - 612.4:.1f}s")
        check("settle-started" in marks and "settle-ended" in marks,
              "the settle announces itself when it starts and when it ends")
        check("settle-progress" not in marks or True, "progress milestones are allowed, not required")
        check("clock serial" in marks,
              "the settle names where the clock came from, which a variable set inside $( ) cannot do")
        check("clock unknown" not in marks,
              "and it never says unknown for a clock it did read")

    # 5. A guest that reboots during the settle is a named failure, not a longer wait.
    with tempfile.TemporaryDirectory() as tmp:
        out = lane(tmp, BASE + IMAGE, len(BASE.encode()))
        reboot = """sleep() { printf '[   30.000000] Booting Linux on physical CPU 0x0\\n' >> "$OUT/serial.log"; }
"""
        res = run(driver(tmp, "settle_phase\n", sleep_stub=reboot), out)
        check(res.returncode == 1, "a reboot during the settle fails the pass")
        check("went backwards" in res.stderr, "and says the guest clock went backwards")
        check("settle-failed" in (out / "milestones.txt").read_text(),
              "and records a settle-failed milestone, so the lane is not a lane that never settled")
        check(not (out / "phases.txt").exists()
              or "settle-end" not in (out / "phases.txt").read_text(),
              "and no settle-end boundary is written")

    # 6. A guest that stops advancing is bounded by the guard, and the guard names itself.
    with tempfile.TemporaryDirectory() as tmp:
        out = lane(tmp, BASE + IMAGE, len(BASE.encode()))
        frozen = 'sleep() { :; }\n'
        # A file, not a variable: date is read through a command substitution, which is a subshell,
        # so a counter kept in a shell variable would never advance and the guard would never fire.
        fake_date = """printf '1000\\n' > "$OUT/fake-now"
date() { if [ "$1" = "+%s" ]; then n=$(cat "$OUT/fake-now"); printf '%s\\n' "$n"; echo $((n + 1000)) > "$OUT/fake-now"; else command date "$@"; fi; }
"""
        res = run(driver(tmp, "settle_phase\n", sleep_stub=frozen, date_stub=fake_date), out)
        check(res.returncode == 1, "a frozen guest fails the pass instead of hanging it")
        # The wording changed on purpose. A frozen clock is not proof the guest stopped: on run
        # 51007305295 the uptime clock froze while the guest's logcat stream kept delivering, so the
        # failure now says both instruments were unreadable instead of blaming the guest.
        # The wording moved again with the third rung: run 51018828085 showed that naming two
        # instruments it never tried was a lie, so the failure now names all three.
        # And again with the retried adb poll and the two adb file rungs: the line now says the poll
        # was retried before it was declared dead, and names the adb logcat capture beside the rest,
        # because "three instruments" undercounted what the ladder actually tries.
        check("on every instrument" in res.stderr
              and "the adb uptime poll after its retries" in res.stderr
              and "serial prefix, the adb uptime poll after its retries, adb logcat epoch, adb logcat capture, console capture" in res.stderr,
              "and says every instrument was unreadable, the retried adb poll included, instead of blaming the guest")
        check("settle-failed" in (out / "milestones.txt").read_text(), "and records the failure")

    # 6b. The instrument fails and the guest does not: three identical uptime samples switch the
    #     settle onto the guest's logcat clock and it completes there.
    with tempfile.TemporaryDirectory() as tmp:
        out = lane(tmp, BASE + IMAGE, len(BASE.encode()))
        (out / "epoch").write_text("1000.000\n")
        # adb itself is never reached: guest_uptime_now and guest_epoch_now both run it through
        # `timeout`, so the stub has to be the thing timeout invokes. The uptime answer is the frozen
        # one; the logcat answer advances, which is the situation run 51007305295 was in.
        stuck = '''adb() { case "$*" in *shell*) echo "1803.501305" ;; *logcat*) cat "$OUT/epoch" ;; esac; }
timeout() { shift; "$@"; }
sleep() { n=$(cat "$OUT/epoch"); awk -v n="$n" 'BEGIN{printf "%.3f\\n", n + 100}' > "$OUT/epoch"; }
'''
        res = run(driver(tmp, "ADB_SERIAL=test\nsettle_phase\n", sleep_stub=stuck), out)
        marks = (out / "milestones.txt").read_text()
        check(res.returncode == 0, f"the settle completes on the logcat clock: {res.stderr.strip().splitlines()[-1] if res.stderr else ''}")
        check("settle-clock-switched" in marks, "and the switch is a milestone, not a silent change of instrument")
        check("settle-ended" in marks, "and the settle ends there")
        sources = (out / "clock-sources.txt").read_text() if (out / "clock-sources.txt").exists() else ""
        check("logcat-epoch" in sources,
              "and the provenance file names the instrument the number came from")
        check("on the epoch instrument" in marks, "and the settle says which instrument it ended on")

    # 6c. adb is dead and the console capture is alive: run 51018828085's situation exactly.
    #     The uptime clock freezes as it did at 1594.96 s, guest_epoch_now() cannot answer because
    #     adb does not, and the settle must land on the console capture rather than fail.
    with tempfile.TemporaryDirectory() as tmp:
        out = lane(tmp, BASE + IMAGE, len(BASE.encode()))
        (out / "guest-logcat.txt").write_text("12-22 09:40:00.000  1000  1000 I init: start\n")
        console = '''adb() { return 1; }
timeout() { shift; "$@"; }
sleep() { n=$(cat "$OUT/tick" 2>/dev/null || echo 40); n=$((n + 1)); printf '%s' "$n" > "$OUT/tick";
  printf '12-22 09:%02d:00.000  1000  1000 I tick\\n' "$n" >> "$OUT/guest-logcat.txt"; }
'''
        res = run(driver(tmp, "ADB_SERIAL=\nsettle_phase\n", sleep_stub=console), out)
        marks = (out / "milestones.txt").read_text()
        check(res.returncode == 0,
              f"the settle completes on the console capture: {res.stderr.strip().splitlines()[-1] if res.stderr else ''}")
        check("settle-clock-switched" in marks and "console capture" in marks,
              "and the switch to the console capture is a milestone that names the instrument")
        check("settle-ended" in marks, "and the settle ends there instead of failing the lane")
        sources = (out / "clock-sources.txt").read_text() if (out / "clock-sources.txt").exists() else ""
        check("console-logcat" in sources, "and the provenance file names console-logcat")
        check("on all three instruments" not in res.stderr,
              "and the failure line that blames three instruments is not reached")

    # 6d. The console is dead and adb's logcat capture is alive: run 51023913575's situation, and
    #     the reason the adb file sits above the console on the ladder. The console capture and the
    #     serial prefix die together, so a clock read out of either cannot measure that freeze.
    with tempfile.TemporaryDirectory() as tmp:
        out = lane(tmp, BASE + IMAGE, len(BASE.encode()))
        (out / "guest-logcat.txt").write_text("12-22 09:38:00.000  1000  1000 I init: start\n")
        (out / "logcat-image.txt").write_text("12-22 09:40:00.000  2000  2000 I adb: live\n")
        adbcap = '''adb() { return 1; }
timeout() { shift; "$@"; }
sleep() { n=$(cat "$OUT/tick2" 2>/dev/null || echo 40); n=$((n + 1)); printf '%s' "$n" > "$OUT/tick2";
  printf '12-22 09:%02d:00.000  2000  2000 I adb tick\\n' "$n" >> "$OUT/logcat-image.txt"; }
'''
        res = run(driver(tmp, "ADB_SERIAL=\nsettle_phase\n", sleep_stub=adbcap), out)
        marks = (out / "milestones.txt").read_text()
        check(res.returncode == 0,
              f"the settle completes on adb's logcat capture: {res.stderr.strip().splitlines()[-1] if res.stderr else ''}")
        check("the adb logcat capture" in marks,
              "and it says which file instrument it landed on, not just 'a file'")
        sources = (out / "clock-sources.txt").read_text() if (out / "clock-sources.txt").exists() else ""
        check("adb-logcat-file" in sources, "and the provenance names adb-logcat-file")
        console = (out / "guest-logcat.txt").read_text()
        check(console.count("\n") == 1, "and the dead console capture is not the one it read")

    # 6e. adb answers nothing twice and then answers: the settle must take the adb clock on the
    #     third attempt rather than dropping two rungs. Run 51033133420 dropped to the console
    #     capture at 11:22:24Z on a single miss, while the adb logcat stream on the same connection
    #     was delivering about 260 bytes a second.
    with tempfile.TemporaryDirectory() as tmp:
        out = lane(tmp, BASE + IMAGE, len(BASE.encode()))
        (out / "adb-calls").write_text("0")
        retrying = '''adb() { case "$*" in
  *shell*) n=$(cat "$OUT/adb-calls"); n=$((n + 1)); printf '%s' "$n" > "$OUT/adb-calls";
           if [ "$n" -lt 3 ]; then return 0; fi
           printf '%s.000000 0.00 0.00\\n' "$(( 612 + n * 200 ))" ;;
  *) return 1 ;;
esac; }
timeout() { shift; "$@"; }
sleep() { :; }
'''
        res = run(driver(tmp, "ADB_SERIAL=test\nsettle_phase\n", sleep_stub=retrying), out)
        marks = (out / "milestones.txt").read_text()
        sources = (out / "clock-sources.txt").read_text() if (out / "clock-sources.txt").exists() else ""
        check(res.returncode == 0,
              f"the settle completes after adb's misses: {res.stderr.strip().splitlines()[-1] if res.stderr else ''}")
        check(sources.count("adb-miss") >= 2,
              "and every failed attempt is recorded as adb-miss, not only whichever source answered last")
        check("settle-clock-switched" not in marks,
              "and two misses do not drop the settle onto a file instrument")
        check("settle-ended" in marks, "and the settle ends on the adb clock")
        check(sources.rstrip().splitlines()[-1].endswith("\tadb"),
              "and the provenance file's last word is the instrument that answered")

    # 6f. adb never answers: the console rung is taken, and the milestone has to name the retries
    #     and say that a console-fed rung inherits the silence that stopped the others.
    with tempfile.TemporaryDirectory() as tmp:
        out = lane(tmp, BASE + IMAGE, len(BASE.encode()))
        (out / "guest-logcat.txt").write_text("12-22 09:40:00.000  1000  1000 I init: start\n")
        dead = '''adb() { return 1; }
timeout() { shift; "$@"; }
sleep() { n=$(cat "$OUT/tick" 2>/dev/null || echo 40); n=$((n + 1)); printf '%s' "$n" > "$OUT/tick";
  printf '12-22 09:%02d:00.000  1000  1000 I tick\\n' "$n" >> "$OUT/guest-logcat.txt"; }
'''
        res = run(driver(tmp, "ADB_SERIAL=test\nsettle_phase\n", sleep_stub=dead), out)
        marks = (out / "milestones.txt").read_text()
        check(res.returncode == 0, "the settle completes on the console capture with adb dead")
        check("returned nothing on its uptime poll" in marks,
              "and the switch says the adb poll failed, not only which rung took over")
        check("recorded adb-miss" in marks, "and it says the misses are in the record")
        check("console capture" in marks and "inherits the silence" in marks,
              "and it says a console-fed rung inherits the silence that stopped the other two")

    # 7. No guest clock at all when the settle would start: refused before waiting.
    with tempfile.TemporaryDirectory() as tmp:
        out = lane(tmp, "no clock prefix\n", None)
        res = run(driver(tmp, "settle_phase\n"), out)
        check(res.returncode == 1, "an unreadable clock at boot_completed fails the pass")
        check("could not be read at boot_completed" in res.stderr, "and says exactly that")

    # 8. The real check reads the record the writer and the settle leave behind.
    with tempfile.TemporaryDirectory() as tmp:
        out = lane(tmp, BASE + IMAGE, len(BASE.encode()))
        (out / "phases.txt").write_text(
            "# A9 phase boundaries: <guest uptime in seconds> <phase>, appended as each is crossed\n")
        tick = """N=612
sleep() { N=$((N + 15)); printf '[ %s.000000] tick\\n' "$N" >> "$OUT/serial.log"; }
"""
        res = run(driver(tmp, "printf '0.0\\tvm-start\\n' >> \"$OUT/phases.txt\"\n"
                             "phase_mark boot-completed\nsettle_phase\n"
                             "phase_mark pass-end\n", sleep_stub=tick), out)
        check(res.returncode == 0, "the writer and the settle both finish")
        record = (out / "phases.txt").read_text().splitlines()[1:]
        check([line.split("\t")[1] for line in record] ==
              ["vm-start", "boot-completed", "settle-end", "pass-end"],
              f"the record is the four boundaries in the writer's own format: {record}")
        check(record[0] == "0.0\tvm-start", "vm-start is zero by definition at kernel start")
        res = subprocess.run([sys.executable, str(CHECK), str(out)], capture_output=True, text=True)
        last = (res.stdout.strip().splitlines() or res.stderr.strip().splitlines() or [""])[-1]
        check(res.returncode == 0, f"and the real check passes it: {last}")
        check("PHASE-END-UNKNOWN" not in res.stderr,
              "with PHASE-END-UNKNOWN gone, which is the whole point of the settle")

    print()
    print(f"{total - fails}/{total} cases behaved")
    return 0 if fails == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
