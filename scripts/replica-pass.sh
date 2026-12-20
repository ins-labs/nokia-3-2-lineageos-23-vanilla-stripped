#!/usr/bin/env bash
# Moos's route, exactly. No strip, no nonce, no 9p capture, no extra services, no loglevel change.
#
#   byte-identical source GSI (both hashes gated)
#   -> plain base boot -> one bounded `adb reboot fastboot`
#   -> in the base boot: append ro.vndk.version=34 to /vendor/build.prop, push the vendor rc and
#      the capture script into /vendor
#   -> flash the same image -> image boot
#   -> serial evidence in order: odsign.key.done, odsign.verification.done, post-fs-data,
#      zygote, system_server, then sys.boot_completed=1 (never the base boot's)
#   -> the guest's own base64 PNG dump, last block wins
set -euo pipefail
cd "$(dirname "$0")"
source ./pins.env
source ./lib.sh
source ./vm.sh

WORK=${ROM_WORK:-/mnt/romtest}
OUT=${OUT:-$WORK/out-replica}
mkdir -p "$OUT"
IMG="$WORK/replica-source.img"

log "replica: Moos's route"

# 1. the image must be the source GSI, byte for byte
fetch_verified "$GSI_ASSET_URL" "$WORK/replica-source.img.xz" "$GSI_ASSET_SIZE" "$GSI_ASSET_SHA256"
xz -dc "$WORK/replica-source.img.xz" > "$IMG"
verify_file "$IMG" "$GSI_RAW_SIZE" "$GSI_RAW_SHA256"
milestone "$OUT" replica-image "xz sha256 $(sha256sum "$WORK/replica-source.img.xz" | cut -d' ' -f1) size $(stat -c %s "$WORK/replica-source.img.xz") | raw sha256 $(sha256sum "$IMG" | cut -d' ' -f1) size $(stat -c %s "$IMG")"

# the VM disk
fetch_verified "$VM_URL" "$WORK/vm.zip" "$VM_SIZE" "$VM_SHA256"
[ -f "$WORK/vm/LineageOS_on_arm64.utm/Data/vda.qcow2" ] || { unzip -o -q "$WORK/vm.zip" -d "$WORK/vm"; rm -f "$WORK/vm.zip"; }
VMDATA="$WORK/vm/LineageOS_on_arm64.utm/Data"
cp -f "$VMDATA/efi_vars.fd" "$OUT/efi_vars.fd"
cp --sparse=always -f "$VMDATA/vda.qcow2" "$OUT/vda.qcow2"
qemu-img create -f qcow2 "$OUT/vdb.qcow2" 8G >/dev/null
SUPER_GROW_FOR="$GSI_RAW_SIZE" patch_vm_cmdline "$OUT/vda.qcow2" "$OUT"

cleanup() {
  touch "$OUT/live-state/stop-console-stream" 2>/dev/null || true
  pkill -P $$ 2>/dev/null || true
  for f in "$OUT"/*.pid; do [ -f "$f" ] && kill "$(cat "$f" 2>/dev/null)" 2>/dev/null || true; done
  qemu_stop "$OUT" || true
}
trap cleanup EXIT

log "base boot"
qemu_start "$OUT"
nohup ./fail-fast.sh "$OUT" "$OUT/serial.log" "$$" > "$OUT/fail-fast.log" 2>&1 &
echo $! > "$OUT/fail-fast.pid"
# The guest console goes to #logs as events plus a 60s heartbeat, so the lane can be read live.
mkdir -p "$OUT/live-state"
nohup ./console-stream.sh "$OUT" "${GITHUB_RUN_ID:-norun}" "${VARIANT:-replica}" > "$OUT/console-stream.out" 2>&1 &
echo $! > "$OUT/console-stream.pid"
wait_for_boot "$OUT" "${STAGE_BASE_BOOT:-900}" base-vm || die "the base VM never reached boot_completed within ${STAGE_BASE_BOOT:-900}s"

# 5. one bounded adb command is all this route needs from adb, plus the pin and the push
ADB_READY=no
for _ in $(seq 1 18); do
  case "$ADB_SERIAL" in *:*) timeout 10 adb connect "$ADB_SERIAL" >/dev/null 2>&1 || true ;; esac
  if timeout 15 adb -s "$ADB_SERIAL" shell 'echo ADB-READY' 2>/dev/null | tr -d '\r' | grep -q ADB-READY; then ADB_READY=yes; break; fi
  sleep 10
done
milestone "$OUT" adb-base-ready "$ADB_READY after at most 180s of bounded reconnects"
[ "$ADB_READY" = yes ] || die "adb never answered in the base VM"

# 2. probe first, before anything is written. replica2's pin silently did nothing and replica3
# died here, so the mount state, the file and the property are recorded before any write.
timeout 90 adb -s "$ADB_SERIAL" shell 'echo "== build.prop"; for f in /vendor/build.prop /vendor/etc/build.prop /system/vendor/build.prop; do if [ -f "$f" ]; then echo "FOUND $f"; else echo "missing $f"; fi; done; echo "== stat"; stat /vendor/build.prop 2>&1 | head -6; echo "== props"; getprop ro.vndk.version; getprop ro.vndk.lite; getprop ro.boot.dynamic_partitions; echo "== ls"; ls -la /vendor 2>&1 | head -20; echo "== mounts"; mount | grep -iE "vendor|system|super" | head -10; echo "== mapper"; ls -l /dev/block/mapper 2>&1 | head -20; echo "== dm"; for d in /sys/block/dm-*; do echo "$d name=$(cat $d/dm/name 2>/dev/null) size=$(cat $d/size 2>/dev/null)"; done' > "$OUT/replica-probe.txt" 2>&1 || true
milestone "$OUT" replica-vendor-probe "$(tr -d '\r' < "$OUT/replica-probe.txt" | tr '\n' '|' | cut -c1-900)"

# 3. the pin. The disk prep already wrote ro.vndk.version=34 into the disk's vendor build.prop,
# so the property should read 34 here. If it does not, fall back to the live edit, and fail
# loudly with both the probe and the edit output rather than continuing without the pin.
VNDK_NOW=$(tr -d '\r' < "$OUT/replica-probe.txt" | sed -n '/^== props$/,/^== ls$/p' | sed -n '2p')
if [ "$VNDK_NOW" = 34 ]; then
  milestone "$OUT" replica-vndk "already 34 from the offline pin"
else
  timeout 60 adb -s "$ADB_SERIAL" root >/dev/null 2>&1 || true
  sleep 5
  timeout 60 adb -s "$ADB_SERIAL" remount >/dev/null 2>&1 || timeout 60 adb -s "$ADB_SERIAL" shell 'mount -o rw,remount /vendor' >/dev/null 2>&1 || true
  timeout 60 adb -s "$ADB_SERIAL" shell 'f=/vendor/build.prop; if grep -q "^ro.vndk.version=" "$f"; then sed -i "s|^ro.vndk.version=.*|ro.vndk.version=34|" "$f"; else echo "ro.vndk.version=34" >> "$f"; fi; grep -n "^ro.vndk.version=" "$f"; getprop ro.vndk.version' > "$OUT/replica-vndk.txt" 2>&1 || true
  milestone "$OUT" replica-vndk "live edit: $(tr -d '\r' < "$OUT/replica-vndk.txt" | tr '\n' '|' | cut -c1-200)"
  VNDK_AFTER=$(timeout 30 adb -s "$ADB_SERIAL" shell getprop ro.vndk.version 2>/dev/null | tr -d '\r')
  [ "$VNDK_AFTER" = 34 ] || die "ro.vndk.version is not 34 in the base boot (probe said '${VNDK_NOW:-empty}', after the live edit '${VNDK_AFTER:-empty}'); probe: $(tr -d '\r' < "$OUT/replica-probe.txt" | tr '\n' '|' | cut -c1-700)"
fi

# 4. the vendor rc and the capture script, and a check that both landed as files
timeout 60 adb -s "$ADB_SERIAL" push scripts/replica/zz-harness-serial.rc /vendor/etc/init/zz-harness-serial.rc > "$OUT/replica-push.log" 2>&1 || true
timeout 60 adb -s "$ADB_SERIAL" push scripts/replica/harness-win.sh /vendor/etc/harness-win.sh >> "$OUT/replica-push.log" 2>&1 || true
timeout 60 adb -s "$ADB_SERIAL" shell 'chmod 0644 /vendor/etc/init/zz-harness-serial.rc; chmod 0755 /vendor/etc/harness-win.sh; ls -l /vendor/etc/init/zz-harness-serial.rc /vendor/etc/harness-win.sh' > "$OUT/replica-push-check.txt" 2>&1 || true
milestone "$OUT" replica-push "$(tr -d '\r' < "$OUT/replica-push-check.txt" | tr '\n' '|' | cut -c1-300)"
# A "No such file or directory" line also contains the filename, so require a real mode line:
# replica2 passed this guard while neither file existed.
for f in zz-harness-serial.rc harness-win.sh; do
  tr -d '\r' < "$OUT/replica-push-check.txt" | grep -qE "^-rw.*$f" || die "the push did not land: $f; push log: $(tr '\n' '|' < "$OUT/replica-push.log" | cut -c1-400) | check: $(tr -d '\r' < "$OUT/replica-push-check.txt" | tr '\n' '|' | cut -c1-300)"
done

# 5. one bounded reboot
milestone "$OUT" reboot-to-fastbootd "budget ${STAGE_FASTBOOT:-600}s"
timeout 60 adb -s "$ADB_SERIAL" reboot fastboot || die "adb reboot fastboot failed"
wait_for_fastboot "${STAGE_FASTBOOT:-600}" || die "fastbootd never answered"
milestone "$OUT" fastbootd-up

# 6. flash, and gate everything after it on flash-done
milestone "$OUT" flash-started "$(basename "$IMG") $(stat -c %s "$IMG") bytes"
timeout "${STAGE_FLASH:-1200}" fastboot -s "tcp:${FB_PORT}" flash system "$IMG" || die "fastboot flash system failed"
milestone "$OUT" flash-done
FLASHED_AT=$(stat -c %s "$OUT/serial.log" 2>/dev/null || echo 0)
timeout 60 fastboot -s "tcp:${FB_PORT}" reboot || true

# 7. the image boot, 1800s minimum, and never the base boot's boot_completed
export BOOT_NONCE=""
wait_for_boot "$OUT" "${STAGE_IMAGE_BOOT:-1800}" image || die "the image did not reach boot_completed within ${STAGE_IMAGE_BOOT:-1800}s"

# 6. the ordered serial evidence, all of it after flash-done
for k in 'odsign.key.done' 'odsign.verification.done' 'post-fs-data' 'zygote' 'system_server'; do
  line=$(tail -c +$((FLASHED_AT + 1)) "$OUT/serial.log" 2>/dev/null | grep -a -- "$k" | head -1 || true)
  if [ -n "$line" ]; then milestone "$OUT" "replica-$k" "$(printf '%s' "$line" | cut -c1-160)"; else milestone "$OUT" "replica-$k-missing" "not in the serial after flash-done"; fi
done

# 9. the last base64 dump the guest wrote
mkdir -p "$OUT/screens"
awk '/===REPLICA-PNG-BEGIN===/{buf="";f=1;next} /===REPLICA-PNG-END===/{f=0;last=buf;next} f{buf=buf $0 "\n"}' "$OUT/serial.log" > "$OUT/screens/replica-settings.b64"
if [ -s "$OUT/screens/replica-settings.b64" ] && base64 -d "$OUT/screens/replica-settings.b64" > "$OUT/screens/replica-settings.png" 2>/dev/null; then
  milestone "$OUT" replica-png "screens/replica-settings.png $(wc -c < "$OUT/screens/replica-settings.png") bytes $(od -An -tu1 -j16 -N8 "$OUT/screens/replica-settings.png" 2>/dev/null | awk '{print $1*16777216+$2*65536+$3*256+$4"x"$5*16777216+$6*65536+$7*256+$8}')"
else
  milestone "$OUT" replica-png-missing "the guest wrote no REPLICA-PNG block that decodes"
fi
log "replica pass finished"
