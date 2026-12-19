#!/usr/bin/env bash
# Take the win evidence the moment it exists: a guest-side screenshot of the booted ROM.
#
# The picture has to come from the guest itself (`screencap` over adb), because that is also the
# proof of a working control path. A host-side screendump of the QEMU window is a different claim
# and is captured separately as screens/boot-*.ppm.
#
# Two rules this follows, because the artifact is what gets judged:
#   - every capture is named with the run id and the guest's own uptime, so it cannot be confused
#     with another run's screen, and the raw screencap is kept beside the png so nobody has to
#     trust a conversion;
#   - a capture is never reported as the win. The verdict line says what the screen actually is:
#     "adb up, UI not there yet" until Settings is the focused activity.
#
# usage: win-capture.sh <outdir> <adb-serial> <deadline-seconds> [run-id]
set -uo pipefail

OUT=${1:?outdir}
SERIAL=${2:-127.0.0.1:5555}
DEADLINE=${3:-900}
RUNID=${4:-${GITHUB_RUN_ID:-norun}}
mkdir -p "$OUT/screens"
LOG="$OUT/win-capture.log"
VERDICT="$OUT/win-verdict.txt"
: > "$LOG"
start=$(date +%s)
i=0
say() { echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) $*" | tee -a "$LOG"; }

while :; do
  now=$(date +%s)
  if [ $((now - start)) -ge "$DEADLINE" ]; then
    say "deadline reached without a guest screencap"
    echo "no guest screencap: adb never answered within ${DEADLINE}s (run $RUNID)" > "$VERDICT"
    break
  fi
  if timeout 20 adb -s "$SERIAL" shell true >/dev/null 2>&1; then
    i=$((i + 1))
    UP=$(timeout 20 adb -s "$SERIAL" shell cut -d. -f1 /proc/uptime 2>/dev/null | tr -d '\r\n ')
    [ -n "$UP" ] || UP=unknown
    BC=$(timeout 20 adb -s "$SERIAL" shell getprop sys.boot_completed 2>/dev/null | tr -d '\r\n ')
    say "adb answered (attempt $i, guest uptime ${UP}s, sys.boot_completed='${BC}')"
    timeout 30 adb -s "$SERIAL" shell getprop ro.lineage.version > "$OUT/guest-lineage-version.txt" 2>&1
    timeout 30 adb -s "$SERIAL" shell getprop ro.build.version.release >> "$OUT/guest-lineage-version.txt" 2>&1
    timeout 30 adb -s "$SERIAL" shell getprop ro.system.build.fingerprint >> "$OUT/guest-lineage-version.txt" 2>&1
    RAW="$OUT/screens/guest-screencap-${RUNID}-t${UP}s.raw"
    PNG="$OUT/screens/guest-screencap-${RUNID}-t${UP}s.png"
    timeout 60 adb -s "$SERIAL" shell screencap /data/local/tmp/harness-win.raw >> "$LOG" 2>&1
    timeout 60 adb -s "$SERIAL" pull /data/local/tmp/harness-win.raw "$RAW" >> "$LOG" 2>&1 || true
    timeout 60 adb -s "$SERIAL" shell screencap -p /data/local/tmp/harness-win.png >> "$LOG" 2>&1
    timeout 60 adb -s "$SERIAL" pull /data/local/tmp/harness-win.png "$PNG" >> "$LOG" 2>&1 || true
    # The win is Settings > About phone showing the ROM version, and a booted image sits on the
    # launcher or the lock screen. Launch the page, let it settle, and only then capture: a
    # screenshot of the launcher would be a boot without the evidence that decides the race.
    LAUNCHER=untried
    if [ "$BC" = "1" ]; then
      if timeout 40 adb -s "$SERIAL" shell am start -a android.settings.DEVICE_INFO_SETTINGS >/dev/null 2>&1; then
        LAUNCHER=intent:android.settings.DEVICE_INFO_SETTINGS
      fi
      sleep 6
      FOCUS_NOW=$(timeout 30 adb -s "$SERIAL" shell dumpsys window 2>/dev/null | grep -m1 -E 'mCurrentFocus|mFocusedApp')
      case "$FOCUS_NOW" in
        *settings*|*Settings*) : ;;
        *)
          if timeout 40 adb -s "$SERIAL" shell am start -n 'com.android.settings/.Settings$MyDeviceInfoActivity' >/dev/null 2>&1; then
            LAUNCHER=intent:component:com.android.settings/.Settings$DeviceInfoSettings
          fi
          sleep 6
          ;;
      esac
      say "about page launch: $LAUNCHER"
    fi
    timeout 60 adb -s "$SERIAL" shell dumpsys window 2>/dev/null | head -80 > "$OUT/guest-windows.txt"
    FOCUS=$(grep -m1 -E 'mCurrentFocus|mFocusedApp' "$OUT/guest-windows.txt" 2>/dev/null | tr -s ' ' | cut -c1-160)
    if [ -s "$PNG" ]; then
      say "GUEST-SCREENCAP-OK run=$RUNID guest=${UP}s png=$PNG raw=$RAW"
    else
      say "screencap produced no file; retrying"
    fi
    case "$FOCUS" in
      *settings*|*Settings*)
        if [ "$BC" = "1" ]; then
          echo "win evidence: run $RUNID, guest uptime ${UP}s, sys.boot_completed=1, launched via ${LAUNCHER:-unknown}, focused activity: $FOCUS" > "$VERDICT"
          say "WIN-CANDIDATE run=$RUNID guest=${UP}s boot_completed=1 focus=$FOCUS"
          break
        fi
        echo "Settings focused but sys.boot_completed='${BC}' (run $RUNID, guest ${UP}s): not the win" > "$VERDICT"
        ;;
      "")
        echo "adb up, UI not there yet: no focused window (run $RUNID, guest ${UP}s, sys.boot_completed='${BC}')" > "$VERDICT"
        ;;
      *)
        echo "adb up, UI not there yet: focus is '$FOCUS' (run $RUNID, guest ${UP}s, sys.boot_completed='${BC}')" > "$VERDICT"
        ;;
    esac
  fi
  sleep 10
done
say "verdict: $(cat "$VERDICT" 2>/dev/null)"
