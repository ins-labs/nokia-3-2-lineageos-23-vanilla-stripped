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
IMGDIR="$SDK/system-images/android-35/google_apis/x86_64"
if [ -n "$STRIP_LIST" ] && [ -f "$STRIP_LIST" ]; then
  milestone "$OUT" strip-list "$STRIP_LIST: $(grep -c . "$STRIP_LIST") commands"
  milestone "$OUT" strip-image-dir "$(ls -l "$IMGDIR" 2>/dev/null | awk 'NR>1{printf "%s(%s) ", $9, $5}' | cut -c1-400)"
  src="$IMGDIR/system.img"
  raw="$OUT/strip-system.img"
  # Do not convert or open the file as one filesystem. An SDK system.img is a raw GPT disk
  # that carries the system/system_ext/product/vendor filesystems as partitions: simg2img
  # refuses it ("Invalid sparse file format at header magic") and debugfs on the file itself
  # refuses it ("Bad magic number in super-block ... Found a gpt partition table"). The first
  # strip validation ran 1772 rm commands against the file, every one of them answered
  # "Filesystem not open", and the lane counted input lines and reported them as removals.
  cp -f "$src" "$raw" || { milestone "$OUT" strip-copy-failed "$src"; exit 1; }
  kind=plain
  if sfdisk -d "$raw" 2>/dev/null | grep -q '^label: gpt'; then kind=gpt; fi
  milestone "$OUT" strip-image-kind "$kind, $(stat -c %s "$raw") bytes"

  # Rewrite the list for one filesystem: /system/system_ext/x is system_ext:/x, /system/x is
  # system:/x. Paths that belong to a filesystem the image does not have stay with system.
  emit_cmds() {  # $1 = part, $2 = other parts present, $3 = output file
    awk -v part="$1" -v present="$2" '{
      p = $2
      if (part != "system") {
        pre1 = "/system/" part "/"; pre2 = "/" part "/"
        if (index(p, pre1) == 1) { print "rm \"" substr(p, length(pre1) + 1) "\""; next }
        if (index(p, pre2) == 1) { print "rm \"" substr(p, length(pre2) + 1) "\""; next }
        next
      }
      n = split(present, others, " ")
      for (i = 1; i <= n; i++) {
        o = others[i]
        if (o == "") continue
        if (index(p, "/system/" o "/") == 1) next
        if (index(p, "/" o "/") == 1) next
      }
      if (index(p, "/system/") == 1) print "rm \"" substr(p, length("/system/") + 1) "\""
    }' "$STRIP_LIST" > "$3"
  }

  # One strip pass over one filesystem, with removals counted from what debugfs actually did.
  strip_fs() {  # $1 = target, $2 = label, $3 = command file
    local target="$1" label="$2" cmds="$3" n errs removed
    n=$(grep -c . "$cmds" 2>/dev/null); n=${n:-0}
    [ "$n" -eq 0 ] && return 0
    debugfs -w -f "$cmds" "$target" > "$OUT/strip-$label.debugfs.log" 2>&1
    errs=$(grep -ciE 'Filesystem not open|File not found|No such file|Not a directory' "$OUT/strip-$label.debugfs.log" 2>/dev/null); errs=${errs:-0}
    removed=$(( n - errs )); [ "$removed" -lt 0 ] && removed=0
    e2fsck -fy "$target" > "$OUT/strip-$label.fsck.log" 2>&1 || true
    milestone "$OUT" strip-$label-done "attempted $n, removed $removed, errors $errs"
  }

  if [ "$kind" = gpt ]; then
    loop=$(sudo losetup -Pf --show "$raw" 2>"$OUT/strip-losetup.log")
    if [ -z "${loop:-}" ]; then
      milestone "$OUT" strip-loop-failed "$(tail -1 "$OUT/strip-losetup.log" 2>/dev/null | cut -c1-160)"
    else
      present=""
      for part in system_ext product vendor; do
        for cand in "$loop"p*; do
          [ -b "$cand" ] || continue
          lbl=$(lsblk -no PARTLABEL "$cand" 2>/dev/null | head -1 | tr -d ' ')
          if [ "$lbl" = "$part" ]; then present="$present $part"; break; fi
        done
      done
      milestone "$OUT" strip-partitions "present:$present"
      for part in system_ext product vendor; do
        case " $present " in *" $part "*) ;; *) continue ;; esac
        dev=""
        for cand in "$loop"p*; do
          [ -b "$cand" ] || continue
          lbl=$(lsblk -no PARTLABEL "$cand" 2>/dev/null | head -1 | tr -d ' ')
          if [ "$lbl" = "$part" ]; then dev="$cand"; break; fi
        done
        [ -z "$dev" ] && continue
        emit_cmds "$part" "$present" "$OUT/strip-$part.cmds"
        strip_fs "$dev" "$part" "$OUT/strip-$part.cmds"
      done
      emit_cmds system "$present" "$OUT/strip-system.cmds"
      dev=""
      for cand in "$loop"p*; do
        [ -b "$cand" ] || continue
        lbl=$(lsblk -no PARTLABEL "$cand" 2>/dev/null | head -1 | tr -d ' ')
        if [ "$lbl" = system ]; then dev="$cand"; break; fi
      done
      if [ -n "$dev" ]; then strip_fs "$dev" system "$OUT/strip-system.cmds"; else milestone "$OUT" strip-system-absent "no system partition in the image"; fi
      sudo losetup -d "$loop" 2>/dev/null || true
      STRIP_SYSTEM="$raw"
    fi
  else
    emit_cmds system "" "$OUT/strip-system.cmds"
    strip_fs "$raw" system "$OUT/strip-system.cmds"
    STRIP_SYSTEM="$raw"
  fi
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
# The emulator assembles the device's disks itself from the SDK image directory, and a
# -system override of a GPT image dies before Android starts ("no init encryptionkey.img" /
# "Encryption is requested but failed to create encrypt partition"). Put the stripped image
# where the emulator already looks for it, and keep the original beside it.
if [ -n "${STRIP_SYSTEM:-}" ]; then
  if sudo cp -f "$IMGDIR/system.img" "$IMGDIR/system.img.orig" 2>/dev/null || cp -f "$IMGDIR/system.img" "$IMGDIR/system.img.orig"; then
    if sudo cp -f "$STRIP_SYSTEM" "$IMGDIR/system.img" 2>/dev/null || cp -f "$STRIP_SYSTEM" "$IMGDIR/system.img"; then
      milestone "$OUT" strip-image-installed "stripped system.img in place at $IMGDIR"
    else
      milestone "$OUT" strip-image-install-failed "could not replace $IMGDIR/system.img"
    fi
  else
    milestone "$OUT" strip-image-install-failed "could not back up $IMGDIR/system.img"
  fi
fi
nohup emulator -avd harness -no-window -no-audio -no-boot-anim -no-snapshot -wipe-data \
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
