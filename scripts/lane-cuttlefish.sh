#!/usr/bin/env bash
# Lane: Cuttlefish on an x86_64 runner with KVM. Cuttlefish is a real AOSP device running on
# the host kernel, and it is what Google's own automated Android testing runs on, so it is the
# lane that says what we could actually test rather than just boot.
#
# Free: GitHub-hosted runners, Google's published apt packages and their public device images.
# No Docker and no source build: the packages come from Google's Artifact Registry repository.
#
# usage: lane-cuttlefish.sh
set -uo pipefail
cd "$(dirname "$0")"
source ./pins.env
source ./lib.sh
set +e   # lib.sh turns on errexit; these helpers use "cond && action" lists

OUT="$WORK/out-cuttlefish"
rm -rf "$OUT"; mkdir -p "$OUT/screens" "$OUT/live-state"
: > "$OUT/serial.log"

if [ ! -e /dev/kvm ]; then
  milestone "$OUT" kvm-missing "no /dev/kvm on this runner; Cuttlefish needs it"
  exit 1
fi
sudo chmod 666 /dev/kvm 2>/dev/null || true
milestone "$OUT" kvm "present, $(ls -l /dev/kvm | awk '{print $1, $3, $4}')"

milestone "$OUT" cf-repo
sudo DEBIAN_FRONTEND=noninteractive apt-get update > "$OUT/apt.log" 2>&1 || true
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
  curl ca-certificates gnupg adb unzip xz-utils >> "$OUT/apt.log" 2>&1 || true
sudo curl -fsSL https://us-apt.pkg.dev/doc/repo-signing-key.gpg -o /etc/apt/trusted.gpg.d/artifact-registry.asc \
  >> "$OUT/apt.log" 2>&1 || { milestone "$OUT" cf-repo-failed "could not fetch the Artifact Registry signing key"; exit 1; }
sudo chmod a+r /etc/apt/trusted.gpg.d/artifact-registry.asc
echo "deb https://us-apt.pkg.dev/projects/android-cuttlefish-artifacts android-cuttlefish main" \
  | sudo tee -a /etc/apt/sources.list.d/artifact-registry.list >/dev/null
sudo DEBIAN_FRONTEND=noninteractive apt-get update >> "$OUT/apt.log" 2>&1 || true
milestone "$OUT" cf-repo-ready

milestone "$OUT" cf-install
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
  cuttlefish-base cuttlefish-user >> "$OUT/cf-install.log" 2>&1 \
  || { milestone "$OUT" cf-install-failed "$(tail -3 "$OUT/cf-install.log" | tr '\n' ' ' | cut -c1-200)"; exit 1; }
command -v cvd >/dev/null 2>&1 \
  || { milestone "$OUT" cf-install-failed "cvd is not on PATH after installing the packages"; exit 1; }
milestone "$OUT" cf-installed "$(cvd version 2>/dev/null | head -1 | cut -c1-80)"

sudo usermod -aG kvm,cvdnetwork,render "$USER" 2>/dev/null || true

milestone "$OUT" cf-fetch
cvd fetch --default_build=aosp-android-latest-release/aosp_cf_x86_64_only_phone-userdebug \
  --target_directory="$WORK/cf" > "$OUT/cf-fetch.log" 2>&1 \
  || { milestone "$OUT" cf-fetch-failed "$(tail -3 "$OUT/cf-fetch.log" | tr '\n' ' ' | cut -c1-200)"; exit 1; }
milestone "$OUT" cf-fetched

# The image under test: a GSI is a raw ext4 system image, which is exactly what Cuttlefish
# boots as system.img. Swap it in after the fetch and before create.
if [ "${CUTTLEFISH_IMAGE:-stock}" = gsi ]; then
  milestone "$OUT" gsi-download
  curl -fL --retry 6 --retry-delay 5 -o "$WORK/source.img.xz" "$GSI_ASSET_URL" > "$OUT/gsi-download.log" 2>&1 \
    || { milestone "$OUT" gsi-download-failed; exit 1; }
  echo "$GSI_ASSET_SHA256  $WORK/source.img.xz" | sha256sum -c - >> "$OUT/gsi-download.log" 2>&1 \
    || { milestone "$OUT" gsi-download-failed "sha256 mismatch"; exit 1; }
  xz -dc "$WORK/source.img.xz" > "$WORK/gsi.img"
  echo "$GSI_RAW_SHA256  $WORK/gsi.img" | sha256sum -c - >> "$OUT/gsi-download.log" 2>&1 \
    || { milestone "$OUT" gsi-download-failed "raw sha256 mismatch"; exit 1; }
  if [ -f "$WORK/cf/system.img" ]; then
    cp -f "$WORK/cf/system.img" "$WORK/cf/system.img.stock"
  fi
  cp -f "$WORK/gsi.img" "$WORK/cf/system.img"
  milestone "$OUT" gsi-swapped "our GSI is system.img: $(stat -c %s "$WORK/gsi.img") bytes, stock kept at system.img.stock"
fi

# Cuttlefish refuses to create a device on a host it has not configured: "Host
# configuration requirements not met. Run `cvd setup`". Do that first, and record what it did.
# cvd checks the calling process's own groups, and usermod only affects a new login session,
# so both setup and create run through a fresh login shell for this user.
as_user() { sudo su - "$USER" -c "cd '$WORK' && $*"; }
milestone "$OUT" cf-setup
as_user "cvd setup" > "$OUT/cf-setup.log" 2>&1 || log "cvd setup returned non-zero; continuing to see what create says"
milestone "$OUT" cf-setup-done "$(tail -2 "$OUT/cf-setup.log" 2>/dev/null | tr '\n' ' ' | cut -c1-160)"

boot_start=$(date +%s)
milestone "$OUT" cf-create
nohup sudo su - "$USER" -c "cd '$WORK' && cvd create --host_path='$WORK/cf' --product_path='$WORK/cf'" >> "$OUT/cf-start.log" 2>&1 &
CF_PID=$!
echo "$CF_PID" > "$OUT/cvd.pid"
nohup ./fail-fast.sh "$OUT" "$OUT/cf-start.log" "$$" > "$OUT/fail-fast.log" 2>&1 &
echo $! > "$OUT/fail-fast.pid"
nohup python3 ./log-reader.py "$OUT" cuttlefish "$OUT/cf-start.log" > "$OUT/log-reader.log" 2>&1 &
echo $! > "$OUT/log-reader.pid"

# Cuttlefish's own interactive views: the WebRTC control panel on 8443 and VNC on 6444.
nohup ./screen-expose.sh "$OUT" cuttlefish 8443 "Cuttlefish WebRTC control panel (native)" || true
nohup ./screen-expose.sh "$OUT" cuttlefish-vnc 6444 "Cuttlefish VNC (native)" || true

booted=0
milestone "$OUT" cf-wait-started "waiting up to 900s for adb on 127.0.0.1:6520"
deadline=$(( $(date +%s) + 900 ))
while [ "$(date +%s)" -lt "$deadline" ]; do
  adb connect 127.0.0.1:6520 >/dev/null 2>&1 || true
  bc=$(adb -s 127.0.0.1:6520 shell getprop sys.boot_completed 2>/dev/null | tr -d '\r\n ')
  echo "$(date -u '+%H:%M:%SZ') boot_completed=${bc:-0}" >> "$OUT/serial.log"
  if [ "$bc" = 1 ]; then booted=1; break; fi
  if ! kill -0 "$CF_PID" 2>/dev/null; then
    milestone "$OUT" cf-died "cvd create exited; see cf-start.log"
    break
  fi
  sleep 10
done

if [ "$booted" = 1 ]; then
  milestone "$OUT" cf-boot_completed "$(( $(date +%s) - boot_start ))s"
  nohup python3 ./screen-server.py 8099 127.0.0.1:6520 > "$OUT/screen-server.log" 2>&1 &
  echo $! > "$OUT/screen-server.pid"
  nohup ./screen-expose.sh "$OUT" cuttlefish-adb 8099 "Cuttlefish screen via adb (tap/swipe/keys)" || true
  nohup ./watch-device.sh "$OUT" 127.0.0.1:6520 10 "$$" > "$OUT/watch.log" 2>&1 &
  echo $! > "$OUT/watch.pid"
  ./probe-capabilities.sh "$OUT" 127.0.0.1:6520 || true
  touch "$OUT/live-state/stop-watch" "$OUT/live-state/stop-reader" 2>/dev/null || true
else
  milestone "$OUT" cf-boot-timeout "$(( $(date +%s) - boot_start ))s"
fi
kill "$CF_PID" 2>/dev/null || true
milestone "$OUT" lane-done "cuttlefish"
