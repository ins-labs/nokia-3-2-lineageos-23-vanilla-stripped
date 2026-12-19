#!/usr/bin/env bash
# Continuous programmatic control: a frame every few seconds, a milestone a minute with what
# the device is doing, and a logcat tail kept on disk. The one-shot probe proves a capability
# once; this keeps proving it while the device is up, so a hang or a crash shows up as a
# change in the live log instead of at the end of a pass.
#
# usage: watch-device.sh <outdir> <adb-serial> [interval-seconds]
set -uo pipefail
cd "$(dirname "$0")"
source ./lib.sh
set +e   # lib.sh turns on errexit; these helpers use "cond && action" lists

OUT=${1:?outdir}
SERIAL=${2:-}
INTERVAL=${3:-10}
LANE_PID=${4:-}
FATAL='FATAL EXCEPTION|WATCHDOG KILLING|WATCHDOG KILL|SIGABRT|ANR in |am_crash|Process .* has died' 
mkdir -p "$OUT/frames"
ADB=(adb)
[ -n "$SERIAL" ] && ADB=(adb -s "$SERIAL")

frames=0
ticks=0
while [ ! -f "$OUT/live-state/stop-watch" ]; do
  if "${ADB[@]}" exec-out screencap -p > "$OUT/frames/.next.png" 2>/dev/null && [ -s "$OUT/frames/.next.png" ]; then
    frames=$((frames + 1))
    mv -f "$OUT/frames/.next.png" "$OUT/frames/frame-$(printf '%05d' "$frames").png"
    # keep the directory bounded so a long pass cannot fill the disk
    if [ "$frames" -gt 120 ]; then
      ls -1t "$OUT/frames"/frame-*.png 2>/dev/null | tail -n +121 | xargs -r rm -f
    fi
  fi
  ticks=$((ticks + 1))
  if [ $((ticks % 6)) -eq 0 ]; then
    "${ADB[@]}" logcat -d -v threadtime > "$OUT/logcat.tail.txt" 2>/dev/null || true
    bad=$(grep -cE 'FATAL EXCEPTION|ANR in |am_crash|Watchdog' "$OUT/logcat.tail.txt" 2>/dev/null || echo 0)
    hit=$(grep -aE "$FATAL" "$OUT/logcat.tail.txt" 2>/dev/null | head -1)
    if [ -n "$hit" ] && [ ! -f "$OUT/live-state/fatal" ]; then
      printf '%s\n' "$hit" | cut -c1-300 > "$OUT/live-state/fatal"
      milestone "$OUT" fatal "logcat: $(cut -c1-200 "$OUT/live-state/fatal")"
      if [ -n "$LANE_PID" ]; then kill -TERM "$LANE_PID" 2>/dev/null || true; fi
    fi
    top=$("${ADB[@]}" shell dumpsys window 2>/dev/null | grep -m1 mCurrentFocus | tr -d '\r' | cut -c1-70)
    bc=$("${ADB[@]}" shell getprop sys.boot_completed 2>/dev/null | tr -d '\r\n ')
    milestone "$OUT" watch "frames=$frames boot_completed=${bc:-0} crashes_or_anr=$bad focus=${top:-?}"
  fi
  sleep "$INTERVAL"
done
milestone "$OUT" watch-stopped "frames=$frames"
