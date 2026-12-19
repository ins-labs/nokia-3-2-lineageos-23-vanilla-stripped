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

PATTERN='Rebooting into recovery|init_user0_failed|Encryption failed|FATAL EXCEPTION|WATCHDOG KILLING|WATCHDOG KILL|SIGABRT|Kernel panic|PANIC:|emulator: ERROR|adb: device offline|Failed to get write lock|make_f2fs failed|No space left on device'
[ -n "$EXTRA" ] && PATTERN="$PATTERN|$EXTRA"

mkdir -p "$OUT/live-state"
seen=0
while [ ! -f "$OUT/live-state/stop-fail-fast" ]; do
  if [ -f "$LOG" ]; then
    total=$(wc -l < "$LOG" 2>/dev/null || echo 0)
    if [ "$total" -gt "$seen" ]; then
      hit=$(tail -n +$((seen + 1)) "$LOG" 2>/dev/null | grep -aE "$PATTERN" | head -1)
      seen=$total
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
