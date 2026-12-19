#!/usr/bin/env bash
# Lane: Android Emulator (AVD, x86_64) on an x86_64 runner with KVM. This is the fast lane
# for testing apps: a KVM-accelerated x86_64 AVD boots in a minute or two, not eight.
#
# Free: GitHub-hosted runners, the Android command line tools, and the emulator's own
# software rendering. No account, no licence purchase.
#
# usage: lane-avd.sh
set -uo pipefail
cd "$(dirname "$0")"
source ./pins.env
source ./lib.sh
set +e   # lib.sh turns on errexit; these helpers use "cond && action" lists

OUT="$WORK/out-avd"
rm -rf "$OUT"; mkdir -p "$OUT/screens"
: > "$OUT/serial.log"

log "KVM check"
ls -l /dev/kvm > "$OUT/kvm.txt" 2>&1 || true
cat /proc/cpuinfo | grep -m1 -E 'vmx|svm' >> "$OUT/kvm.txt" 2>&1 || true
if [ -e /dev/kvm ]; then
  sudo chmod 666 /dev/kvm 2>/dev/null || true
  echo "KERNEL==\"kvm\", GROUP=\"kvm\", MODE=\"0666\"" | sudo tee /etc/udev/rules.d/99-kvm.rules >/dev/null 2>&1 || true
  sudo udevadm control --reload-rules 2>/dev/null || true
  sudo udevadm trigger 2>/dev/null || true
fi
milestone "$OUT" kvm "$(grep -c . "$OUT/kvm.txt" 2>/dev/null || echo 0) lines: $(tail -1 "$OUT/kvm.txt" 2>/dev/null | cut -c1-80)"

SDK="$WORK/android-sdk"
mkdir -p "$SDK/cmdline-tools"
if [ ! -x "$SDK/cmdline-tools/latest/bin/sdkmanager" ]; then
  milestone "$OUT" sdk-download
  curl -fL --retry 4 --retry-delay 3 -o "$WORK/cmdline-tools.zip" \
    https://dl.google.com/android/repository/commandlinetools-linux-11076708_latest.zip \
    > "$OUT/sdk-download.log" 2>&1 || { milestone "$OUT" sdk-download-failed; log "could not download the command line tools"; exit 1; }
  unzip -q -o "$WORK/cmdline-tools.zip" -d "$SDK/cmdline-tools" >> "$OUT/sdk-download.log" 2>&1
  mv "$SDK/cmdline-tools/cmdline-tools" "$SDK/cmdline-tools/latest" 2>/dev/null || true
fi
export ANDROID_HOME="$SDK" ANDROID_SDK_ROOT="$SDK"
# avdmanager and the emulator must agree on where AVDs live, or the emulator answers
# "Unknown AVD name" even though the AVD was just created.
export ANDROID_USER_HOME="$HOME/.android"
export ANDROID_AVD_HOME="$HOME/.android/avd"
mkdir -p "$ANDROID_AVD_HOME"
export PATH="$SDK/cmdline-tools/latest/bin:$SDK/platform-tools:$SDK/emulator:$PATH"

milestone "$OUT" sdk-install
yes | sdkmanager --licenses > "$OUT/sdk-licenses.log" 2>&1 || true
sdkmanager --install "platform-tools" "emulator" "system-images;android-35;google_apis;x86_64" \
  > "$OUT/sdk-install.log" 2>&1 || { milestone "$OUT" sdk-install-failed "$(tail -2 "$OUT/sdk-install.log" | tr '\n' ' ' | cut -c1-160)"; exit 1; }
milestone "$OUT" sdk-installed

# Optional: apply the project's strip list to the x86_64 system image before booting, so the
# same list that is meant for the arm64 GSI is exercised on a device that boots here. The
# list is written against the GSI's nested layout (/system/app/...), while an SDK system image
# keeps those directories at its root, so each path is rebased by dropping the leading /system.
STRIP_LIST=${STRIP_LIST:-}
# The lane runs from scripts/, so a repo-relative list path has to be resolved against the
# repo root or the file is simply not found and the strip silently does nothing.
case "$STRIP_LIST" in
  "") ;;
  /*) ;;
  *) STRIP_LIST="$(cd .. && pwd)/$STRIP_LIST" ;;
esac
STRIP_SYSTEM=""
if [ -n "$STRIP_LIST" ] && [ ! -f "$STRIP_LIST" ]; then
  milestone "$OUT" strip-list-missing "$STRIP_LIST does not exist; booting the image unstripped"
fi
if [ -n "$STRIP_LIST" ] && [ -f "$STRIP_LIST" ]; then
  IMGDIR="$SDK/system-images/android-35/google_apis/x86_64"
  milestone "$OUT" strip-list "$STRIP_LIST: $(grep -c . "$STRIP_LIST") commands"
  milestone "$OUT" strip-image-dir "$(ls -l "$IMGDIR" 2>/dev/null | awk 'NR>1{printf "%s(%s) ", $9, $5}' | cut -c1-400)"
  # In an SDK system image product and system_ext may be their own images or plain directories
  # inside system.img. Route each path to the image that actually exists, and fall back to
  # system.img (dropping only the leading /system) when there is no separate image.
  HAS_PRODUCT=0; [ -f "$IMGDIR/product.img" ] && HAS_PRODUCT=1
  HAS_SYSTEMEXT=0; [ -f "$IMGDIR/system_ext.img" ] && HAS_SYSTEMEXT=1
  milestone "$OUT" strip-images "product.img=$HAS_PRODUCT system_ext.img=$HAS_SYSTEMEXT"
  for part in system product system_ext; do
    src="$IMGDIR/$part.img"
    [ -f "$src" ] || continue
    raw="$OUT/strip-$part.img"
    if command -v simg2img >/dev/null 2>&1; then
      simg2img "$src" "$raw" >"$OUT/strip-$part.simg2img.log" 2>&1 || cp -f "$src" "$raw"
    else
      cp -f "$src" "$raw"
    fi
    awk -v part="$part" -v hasprod="$HAS_PRODUCT" -v hasext="$HAS_SYSTEMEXT" '{
      p=$2
      if (part == "system") {
        if (hasprod == 1 && p ~ /^\/system\/product\//) next
        if (hasext == 1 && p ~ /^\/system\/system_ext\//) next
        sub("^/system", "")
      } else {
        if (index(p, "/system/" part "/") != 1) next
        sub("^/system/" part, "")
      }
      if (p != "") print "rm \"" p "\""
    }' "$STRIP_LIST" > "$OUT/strip-$part.cmds"
    n=$(grep -c . "$OUT/strip-$part.cmds" 2>/dev/null || echo 0)
    milestone "$OUT" strip-$part-paths "$n paths targeted in $part.img ($(stat -c %s "$raw" 2>/dev/null) bytes)"
    if [ "$n" -gt 0 ]; then
      debugfs -w -f "$OUT/strip-$part.cmds" "$raw" > "$OUT/strip-$part.debugfs.log" 2>&1
      e2fsck -fy "$raw" > "$OUT/strip-$part.fsck.log" 2>&1 || true
      removed=$(grep -c '^rm' "$OUT/strip-$part.debugfs.log" 2>/dev/null || echo 0)
      missing=$(grep -ci 'not found\|File not found\|No such file' "$OUT/strip-$part.debugfs.log" 2>/dev/null || echo 0)
      milestone "$OUT" strip-$part-done "attempted $n, removed-lines $removed, not-found $missing, fsck $(grep -c . "$OUT/strip-$part.fsck.log" 2>/dev/null) lines"
    fi
    [ "$part" = system ] && STRIP_SYSTEM="$raw"
    [ "$part" = product ] && STRIP_PRODUCT="$raw"
    [ "$part" = system_ext ] && STRIP_SYSTEMEXT="$raw"
  done
fi

milestone "$OUT" avd-create
echo no | avdmanager create avd --force -n harness -k "system-images;android-35;google_apis;x86_64" -d pixel_5 \
  > "$OUT/avd-create.log" 2>&1 || { milestone "$OUT" avd-create-failed "$(tail -2 "$OUT/avd-create.log" | tr '\n' ' ' | cut -c1-160)"; exit 1; }
emulator -list-avds > "$OUT/avd-list.txt" 2>&1 || true
if ! grep -qx harness "$OUT/avd-list.txt"; then
  milestone "$OUT" avd-create-failed "the emulator does not see the AVD; -list-avds says: $(tr '\n' ' ' < "$OUT/avd-list.txt" | cut -c1-160)"
  exit 1
fi
milestone "$OUT" avd-visible "emulator -list-avds sees harness (avd home $ANDROID_AVD_HOME)"

boot_start=$(date +%s)
milestone "$OUT" avd-boot-started
strip_args=()
[ -n "${STRIP_SYSTEM:-}" ] && strip_args+=(-system "$STRIP_SYSTEM")
[ -n "${STRIP_PRODUCT:-}" ] && strip_args+=(-product "$STRIP_PRODUCT")
[ -n "${STRIP_SYSTEMEXT:-}" ] && strip_args+=(-system_ext "$STRIP_SYSTEMEXT")
[ ${#strip_args[@]} -gt 0 ] && milestone "$OUT" strip-boot-images "${strip_args[*]}"
nohup emulator -avd harness -no-window -no-audio -no-boot-anim -no-snapshot -wipe-data \
  "${strip_args[@]}" \
  -gpu swiftshader_indirect -accel on -camera-back none -camera-front none \
  >> "$OUT/serial.log" 2>&1 &
EMU_PID=$!
echo "$EMU_PID" > "$OUT/emulator.pid"
sleep 12
if ! kill -0 "$EMU_PID" 2>/dev/null; then
  milestone "$OUT" avd-died "emulator exited within 12s: $(grep -aE 'ERROR|error' "$OUT/serial.log" | tail -2 | tr '\n' ' ' | cut -c1-200)"
  exit 1
fi
milestone "$OUT" avd-running "emulator alive after 12s"
if command -v emulator >/dev/null 2>&1; then
  emulator -accel-check > "$OUT/accel-check.txt" 2>&1 || true
  milestone "$OUT" avd-accel "$(tr '\n' ' ' < "$OUT/accel-check.txt" | tr -s ' ' | cut -c1-160)"
fi
grep -aE 'KVM|kvm|accel|HAXM|gvm|ERROR|WARNING' "$OUT/serial.log" 2>/dev/null | tail -4 > "$OUT/emulator-flags.txt" || true
milestone "$OUT" avd-emulator-log "$(tr '\n' ' | ' < "$OUT/emulator-flags.txt" 2>/dev/null | cut -c1-240)"

adb start-server >/dev/null 2>&1 || true
nohup ./fail-fast.sh "$OUT" "$OUT/serial.log" "$$" > "$OUT/fail-fast.log" 2>&1 &
echo $! > "$OUT/fail-fast.pid"
nohup python3 ./log-reader.py "$OUT" avd "$OUT/serial.log" > "$OUT/log-reader.log" 2>&1 &
echo $! > "$OUT/log-reader.pid"

# The screen a human can open and drive, and a watcher that keeps looking.
nohup python3 ./screen-server.py 8099 > "$OUT/screen-server.log" 2>&1 &
echo $! > "$OUT/screen-server.pid"
nohup ./screen-expose.sh "$OUT" avd 8099 "AVD x86_64 (Android Emulator, KVM)" || true
nohup ./watch-device.sh "$OUT" "" 10 "$$" > "$OUT/watch.log" 2>&1 &
echo $! > "$OUT/watch.pid"
deadline=$(( $(date +%s) + ${BOOT_WAIT_SECONDS:-420} ))
booted=0
while [ "$(date +%s)" -lt "$deadline" ]; do
  state=$(adb get-state 2>/dev/null | tr -d '\r')
  bc=$(adb shell getprop sys.boot_completed 2>/dev/null | tr -d '\r\n ')
  echo "$(date -u '+%H:%M:%SZ') state=${state:-none} boot_completed=${bc:-0}" >> "$OUT/serial.log"
  if [ "$bc" = 1 ]; then booted=1; break; fi
  if ! kill -0 "$EMU_PID" 2>/dev/null; then
    milestone "$OUT" avd-died "emulator process exited; see serial.log"
    break
  fi
  sleep 5
done
if [ "$booted" = 1 ]; then
  milestone "$OUT" avd-boot_completed "$(( $(date +%s) - boot_start ))s"
else
  milestone "$OUT" avd-boot-timeout "$(( $(date +%s) - boot_start ))s, boot_completed=${bc:-0}"
fi

./probe-capabilities.sh "$OUT" || true

HOLD=${HOLD_MINUTES:-0}
if [ "$HOLD" -gt 0 ] 2>/dev/null; then
  milestone "$OUT" avd-hold-started "staying up for ${HOLD} minutes so the screen link keeps working"
  end=$(( $(date +%s) + HOLD * 60 ))
  while [ "$(date +%s)" -lt "$end" ]; do
    if ! kill -0 "$EMU_PID" 2>/dev/null; then
      milestone "$OUT" avd-died-during-hold "the emulator exited while holding open"
      break
    fi
    sleep 30
  done
  milestone "$OUT" avd-hold-ended "${HOLD} minutes elapsed; the screen link is about to stop working"
fi
touch "$OUT/live-state/stop-watch" "$OUT/live-state/stop-reader" 2>/dev/null || true
kill "$EMU_PID" 2>/dev/null || true
milestone "$OUT" lane-done "avd"
