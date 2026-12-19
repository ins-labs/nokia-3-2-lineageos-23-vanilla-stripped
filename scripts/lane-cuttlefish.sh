#!/usr/bin/env bash
# Lane: Cuttlefish on an x86_64 runner with KVM. Cuttlefish is a real AOSP device running on
# the host kernel, and it is what Google's own automated Android testing runs on, so it is the
# lane that says what we could actually test rather than just boot.
#
# Free: GitHub-hosted runners and Google's open source Cuttlefish packages and images.
# No Docker: the packages are built and installed natively, per the standing constraint.
#
# usage: lane-cuttlefish.sh
set -uo pipefail
cd "$(dirname "$0")"
source ./pins.env
source ./lib.sh

OUT="$WORK/out-cuttlefish"
rm -rf "$OUT"; mkdir -p "$OUT/screens"
: > "$OUT/serial.log"

if [ ! -e /dev/kvm ]; then
  milestone "$OUT" kvm-missing "no /dev/kvm on this runner; Cuttlefish needs it"
  exit 1
fi
sudo chmod 666 /dev/kvm 2>/dev/null || true
milestone "$OUT" kvm "present, $(ls -l /dev/kvm | awk '{print $1, $3, $4}')"

milestone "$OUT" cf-build-deps
sudo DEBIAN_FRONTEND=noninteractive apt-get update > "$OUT/apt.log" 2>&1 || true
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
  git devscripts equivs debhelper config-package-dev lsb-release \
  >> "$OUT/apt.log" 2>&1 || { milestone "$OUT" cf-build-deps-failed "$(tail -2 "$OUT/apt.log" | tr '\n' ' ' | cut -c1-160)"; exit 1; }

if [ ! -d "$WORK/android-cuttlefish" ]; then
  milestone "$OUT" cf-clone
  git clone --depth 1 https://github.com/google/android-cuttlefish "$WORK/android-cuttlefish" \
    > "$OUT/cf-clone.log" 2>&1 || { milestone "$OUT" cf-clone-failed; exit 1; }
fi

milestone "$OUT" cf-packages-building
( cd "$WORK/android-cuttlefish" && tools/buildutils/build_packages.sh ) > "$OUT/cf-build.log" 2>&1 \
  || { milestone "$OUT" cf-packages-failed "$(tail -3 "$OUT/cf-build.log" | tr '\n' ' ' | cut -c1-200)"; exit 1; }
milestone "$OUT" cf-packages-built

sudo dpkg -i "$WORK"/android-cuttlefish/cuttlefish-base_*.deb "$WORK"/android-cuttlefish/cuttlefish-user_*.deb \
  > "$OUT/cf-install.log" 2>&1 || {
    sudo DEBIAN_FRONTEND=noninteractive apt-get install -fy >> "$OUT/cf-install.log" 2>&1 || true
  }
command -v cvd >/dev/null 2>&1 && milestone "$OUT" cf-installed "$(cvd version 2>/dev/null | head -1)" \
  || { milestone "$OUT" cf-install-failed "$(tail -3 "$OUT/cf-install.log" | tr '\n' ' ' | cut -c1-200)"; exit 1; }

# cvd needs the kvm, cvdnetwork and render groups, and group membership only applies to a new
# login session, so the rest runs through a fresh login shell for this user.
sudo usermod -aG kvm,cvdnetwork,render "$USER" 2>/dev/null || true
as_user() { sudo su - "$USER" -c "cd '$WORK/android-cuttlefish' && $*"; }

milestone "$OUT" cf-fetch
as_user "cvd fetch --default_build=aosp-main/aosp_cf_x86_64_phone-userdebug --target_directory=$WORK/cf" \
  > "$OUT/cf-fetch.log" 2>&1 || { milestone "$OUT" cf-fetch-failed "$(tail -3 "$OUT/cf-fetch.log" | tr '\n' ' ' | cut -c1-200)"; exit 1; }
milestone "$OUT" cf-fetched

boot_start=$(date +%s)
nohup ./fail-fast.sh "$OUT" "$OUT/cf-start.log" "$$" > "$OUT/fail-fast.log" 2>&1 &
echo $! > "$OUT/fail-fast.pid"
nohup python3 ./log-reader.py "$OUT" cuttlefish "$OUT/cf-start.log" > "$OUT/log-reader.log" 2>&1 &
echo $! > "$OUT/log-reader.pid"
milestone "$OUT" cf-start
as_user "cvd start --num_instances=1" > "$OUT/cf-start.log" 2>&1 \
  || { milestone "$OUT" cf-start-failed "$(tail -3 "$OUT/cf-start.log" | tr '\n' ' ' | cut -c1-200)"; exit 1; }

# Cuttlefish's own interactive views first: the WebRTC control panel on 8443 and VNC on 6444.
mkdir -p "$OUT/live-state"
./screen-expose.sh "$OUT" cuttlefish 8443 "Cuttlefish WebRTC control panel (native)" || true
./screen-expose.sh "$OUT" cuttlefish-vnc 6444 "Cuttlefish VNC (native)" || true

# Cuttlefish exposes adb on 127.0.0.1:6520 for instance 1.
booted=0
deadline=$(( $(date +%s) + 600 ))
while [ "$(date +%s)" -lt "$deadline" ]; do
  adb connect 127.0.0.1:6520 >/dev/null 2>&1 || true
  bc=$(adb -s 127.0.0.1:6520 shell getprop sys.boot_completed 2>/dev/null | tr -d '\r\n ')
  echo "$(date -u '+%H:%M:%SZ') boot_completed=${bc:-0}" >> "$OUT/serial.log"
  if [ "$bc" = 1 ]; then booted=1; break; fi
  sleep 10
done
if [ "$booted" = 1 ]; then
  milestone "$OUT" cf-boot_completed "$(( $(date +%s) - boot_start ))s"
  nohup python3 ./screen-server.py 8099 127.0.0.1:6520 > "$OUT/screen-server.log" 2>&1 &
  echo $! > "$OUT/screen-server.pid"
  ./screen-expose.sh "$OUT" cuttlefish-adb 8099 "Cuttlefish screen via adb (tap/swipe/keys)" || true
  nohup ./watch-device.sh "$OUT" 127.0.0.1:6520 10 "$$" > "$OUT/watch.log" 2>&1 &
  echo $! > "$OUT/watch.pid"
  ./probe-capabilities.sh "$OUT" 127.0.0.1:6520 || true
  touch "$OUT/live-state/stop-watch" 2>/dev/null || true
else
  milestone "$OUT" cf-boot-timeout "$(( $(date +%s) - boot_start ))s"
fi
as_user "cvd stop" > "$OUT/cf-stop.log" 2>&1 || true
milestone "$OUT" lane-done "cuttlefish"
