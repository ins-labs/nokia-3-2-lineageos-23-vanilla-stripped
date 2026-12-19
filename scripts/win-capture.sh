#!/usr/bin/env bash
# Take the win evidence the moment it exists: a guest-side screenshot of the booted ROM.
#
# The picture has to come from the guest itself (`screencap` over adb), because that is also the
# proof of a working control path. A host-side screendump of the QEMU window is not the same
# claim and is already captured separately.
#
# Runs beside the boot wait and keeps trying: adb answers late on this ROM, and the interesting
# moment is the first one where the shell answers at all.
#
# usage: win-capture.sh <outdir> <adb-serial> <deadline-seconds>
set -uo pipefail

OUT=${1:?outdir}
SERIAL=${2:-127.0.0.1:5555}
DEADLINE=${3:-900}
mkdir -p "$OUT/screens"
LOG="$OUT/win-capture.log"
: > "$LOG"
start=$(date +%s)
i=0
while :; do
  now=$(date +%s)
  [ $((now - start)) -ge "$DEADLINE" ] && { echo "$(date -u +%H:%M:%SZ) deadline reached without a guest screencap" >> "$LOG"; break; }
  if timeout 20 adb -s "$SERIAL" shell true >/dev/null 2>&1; then
    i=$((i + 1))
    echo "$(date -u +%H:%M:%SZ) adb answered (attempt $i)" >> "$LOG"
    timeout 30 adb -s "$SERIAL" shell getprop sys.boot_completed >> "$LOG" 2>&1
    timeout 30 adb -s "$SERIAL" shell getprop ro.lineage.version > "$OUT/guest-lineage-version.txt" 2>&1
    timeout 30 adb -s "$SERIAL" shell getprop ro.build.version.release >> "$OUT/guest-lineage-version.txt" 2>&1
    timeout 30 adb -s "$SERIAL" shell getprop ro.system.build.fingerprint >> "$OUT/guest-lineage-version.txt" 2>&1
    timeout 60 adb -s "$SERIAL" shell screencap -p /data/local/tmp/harness-win.png >> "$LOG" 2>&1
    if timeout 60 adb -s "$SERIAL" pull /data/local/tmp/harness-win.png "$OUT/screens/guest-screencap-$i.png" >> "$LOG" 2>&1; then
      echo "$(date -u +%H:%M:%SZ) GUEST-SCREENCAP-OK screens/guest-screencap-$i.png" >> "$LOG"
    else
      echo "$(date -u +%H:%M:%SZ) screencap failed; retrying" >> "$LOG"
    fi
    timeout 60 adb -s "$SERIAL" shell dumpsys window 2>/dev/null | head -60 > "$OUT/guest-windows.txt"
    # Once the guest has answered and a screencap landed, keep going only until boot_completed.
    if [ -s "$OUT/screens/guest-screencap-$i.png" ] && [ "$(timeout 20 adb -s "$SERIAL" shell getprop sys.boot_completed 2>/dev/null | tr -d '\r\n ')" = "1" ]; then
      echo "$(date -u +%H:%M:%SZ) boot_completed with a guest screencap in hand" >> "$LOG"
      break
    fi
  fi
  sleep 10
done
