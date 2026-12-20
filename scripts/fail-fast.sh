#!/usr/bin/env bash
# End a stage the moment its log shows a fatal condition, instead of waiting out a budget.
#
# The live log is already streamed; this is what makes it react. A matched line is written as
# a milestone (so it lands in Loki and in the artifact) and the stage process is terminated,
# so a lane that has already failed costs seconds rather than ten minutes.
#
# usage: fail-fast.sh <outdir> <logfile> [pid-to-terminate] [extra-pattern]
set -uo pipefail
cd "$(dirname "$0")"
source ./lib.sh
set +e   # lib.sh turns on errexit; these helpers use "cond && action" lists

OUT=${1:?outdir}
LOG=${2:?logfile}
PID=${3:-}
EXTRA=${4:-}

# App crashes are deliberately not in this list. The base VM's own ROM crashes apps on this
# slow TCG host - run 50522690544 died at 18:34:23 on
#   init: Untracked process (pid: 2330 name: (droid.bluetooth) ... received SIGABRT
# during reboot-to-fastbootd, eleven minutes before the image under test was ever flashed.
# That is the VM's ROM misbehaving, not the harness or the image, and the thing that judges
# the image is the boot gate and tests.py, not a grep over the base VM's log. Keep the
# signals that mean this pass cannot produce a result, and adbd's own abort by name.
PATTERN='Rebooting into recovery|init_user0_failed|Encryption failed|WATCHDOG KILLING|Kernel panic|PANIC:|emulator: ERROR|Failed to get write lock|make_f2fs failed|No space left on device'
# Noise that must not end a pass, only be recorded. Run 50525748476 died at guest t=69 on
#   avc: denied { dyntransition } for comm="adbd" ...
# which is the expected permissive-mode denial that SELINUX_MODE=permissive exists to allow;
# the pass was eleven minutes from the image. 'adb: device offline' is a command hitting a
# device mid-restart (adb root does exactly that), not a stage that cannot finish - the boot
# gates already treat a missing adb as a fact to record, not a reason to die.
# Two more that must never end a pass, both seen on the route that boots repeatedly:
#   - the ROM's own shutdown SIGABRT at reboot-to-fastbootd (the app crash above, at the moment
#     the guest is going down anyway),
#   - `binder: BR_FAILED_REPLY` / error -28 after boot, which is a dead binder client, not a boot.
# They are recorded as noteworthy and nothing more. Do not move them into PATTERN.
NOTE_PATTERN='comm="adbd"|adb: device offline|name: (adbd)|FATAL EXCEPTION|SIGABRT|BR_FAILED_REPLY|binder.*error -28'
[ -n "$EXTRA" ] && PATTERN="$PATTERN|$EXTRA"

mkdir -p "$OUT/live-state"
seen=0
while [ ! -f "$OUT/live-state/stop-fail-fast" ]; do
  if [ -f "$LOG" ]; then
    total=$(wc -l < "$LOG" 2>/dev/null || echo 0)
    if [ "$total" -gt "$seen" ]; then
      fresh=$(tail -n +$((seen + 1)) "$LOG" 2>/dev/null)
      hit=$(printf '%s\n' "$fresh" | grep -aE "$PATTERN" | head -1)
      note=$(printf '%s\n' "$fresh" | grep -aE "$NOTE_PATTERN" | head -1)
      seen=$total
      if [ -n "$note" ] && [ -z "$hit" ]; then
        milestone "$OUT" noteworthy "$(printf '%s' "$note" | cut -c1-200)"
      fi
      if [ -n "$hit" ]; then
        printf '%s\n' "$hit" | cut -c1-300 > "$OUT/fatal.txt"
        milestone "$OUT" fatal "$(cut -c1-200 "$OUT/fatal.txt")"
        if [ -n "$PID" ]; then
          log "fatal line matched; terminating stage pid $PID"
          kill -TERM "$PID" 2>/dev/null || true
        fi
        exit 0
      fi
    fi
  fi
  sleep 1
done
