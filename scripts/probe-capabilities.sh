#!/usr/bin/env bash
# What a running Android device can actually do, in the terms a test harness needs: adb,
# the build it reports, installing an APK, launching it, taking a screenshot, sending input,
# and reading logcat. Any emulator stack we would use for automated app testing has to pass
# every one of these; the ROM pass runs the same checks on the image under test.
#
# usage: probe-capabilities.sh <outdir> [adb-serial]
set -uo pipefail
cd "$(dirname "$0")"
source ./pins.env
source ./lib.sh
set +e   # lib.sh turns on errexit; these helpers use "cond && action" lists

OUT=${1:?outdir}
SERIAL_ARG=${2:-}
if [ -n "$SERIAL_ARG" ]; then
  ADB=(adb -s "$SERIAL_ARG")
else
  ADB=(adb)
fi
mkdir -p "$OUT/screens"
RESULT="$OUT/probe.txt"
: > "$RESULT"

say() { # name value
  printf '%s: %s\n' "$1" "$2" >> "$RESULT"
  milestone "$OUT" "probe-$1" "$2"
}

start=$(date +%s)

if "${ADB[@]}" get-state >/dev/null 2>&1; then
  say adb yes
else
  say adb no
  log "no adb; nothing further can be probed"
  exit 1
fi

release=$("${ADB[@]}" shell getprop ro.build.version.release 2>/dev/null | tr -d '\r')
sdk=$("${ADB[@]}" shell getprop ro.build.version.sdk 2>/dev/null | tr -d '\r')
fingerprint=$("${ADB[@]}" shell getprop ro.build.fingerprint 2>/dev/null | tr -d '\r')
boot=$("${ADB[@]}" shell getprop sys.boot_completed 2>/dev/null | tr -d '\r\n ')
say release "Android ${release:-?} (sdk ${sdk:-?})"
say boot_completed "${boot:-0}"
say fingerprint "${fingerprint:-?}"
say boot_seconds "$(( $(date +%s) - start ))"

# An APK from a known project, pinned by size and hash: installing one proves the package
# manager and the install path work, which is the point of an app-testing harness.
apk="$WORK/test.apk"
mkdir -p "$WORK"
if [ ! -s "$apk" ] || [ "$(stat -c %s "$apk")" != "$TEST_APK_SIZE" ]; then
  curl -fL --retry 4 --retry-delay 3 -o "$apk" "$TEST_APK_URL" >/dev/null 2>&1 || true
fi
if [ -s "$apk" ] && echo "$TEST_APK_SHA256  $apk" | sha256sum -c - >/dev/null 2>&1; then
  if "${ADB[@]}" install -r -g "$apk" > "$OUT/install.log" 2>&1; then
    say apk_install yes
  else
    say apk_install "no ($(tail -1 "$OUT/install.log" | tr -d '\r'))"
  fi
  if "${ADB[@]}" shell monkey -p "$TEST_APK_PACKAGE" -c android.intent.category.LAUNCHER 1 > "$OUT/launch.log" 2>&1; then
    say apk_launch yes
  else
    say apk_launch "no ($(tail -1 "$OUT/launch.log" | tr -d '\r'))"
  fi
  if "${ADB[@]}" shell pm list packages 2>/dev/null | tr -d '\r' | grep -qx "package:$TEST_APK_PACKAGE"; then
    say apk_installed yes
  else
    say apk_installed no
  fi
else
  say apk_install "no (could not fetch or verify the test APK)"
  say apk_launch skip
  say apk_installed skip
fi

if "${ADB[@]}" exec-out screencap -p > "$OUT/screens/probe.png" 2>/dev/null && [ -s "$OUT/screens/probe.png" ]; then
  say screencap "$(stat -c %s "$OUT/screens/probe.png") bytes"
else
  say screencap no
fi

if "${ADB[@]}" shell input tap 400 400 >/dev/null 2>&1; then
  say input yes
else
  say input no
fi

if "${ADB[@]}" shell input keyevent KEYCODE_HOME >/dev/null 2>&1; then
  say keyevent yes
else
  say keyevent no
fi

"${ADB[@]}" logcat -d -v threadtime > "$OUT/logcat.txt" 2>/dev/null || true
say logcat_lines "$(wc -l < "$OUT/logcat.txt" 2>/dev/null || echo 0)"

say shell_id "$("${ADB[@]}" shell id 2>/dev/null | tr -d '\r' | cut -c1-60)"

log "probe results:"
sed 's/^/    /' "$RESULT" >&2
