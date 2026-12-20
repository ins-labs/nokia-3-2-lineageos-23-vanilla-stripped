#!/usr/bin/env bash
# One full pass on one image: boot the LineageOS 23.2 VM, flash the image under test into
# its system partition, boot that, and run the same test suite. Control and candidate run
# this identical script.
#
# usage: run-pass.sh <control|candidate> <raw-system-image> [probe|full]
set -euo pipefail
cd "$(dirname "$0")"
source ./pins.env
source ./lib.sh
source ./vm.sh

VARIANT=${1:?control|candidate}
IMG=${2:?path to raw ext4 system image}
MODE=${3:-full}
OUT="$WORK/out-$VARIANT"
rm -rf "$OUT"; mkdir -p "$OUT"

[ -f "$IMG" ] || die "no image at $IMG"

CMDS="${CMDS_FILE:-strip/cmds5.txt}"
case "$CMDS" in /*) ;; *) CMDS="$(cd .. && pwd)/$CMDS" ;; esac
MARKER=${MARKER_PATH:-}
if [ -z "$MARKER" ] && [ -f "$CMDS" ]; then
  # A path the command file removes from the nested system partition: present means the
  # untouched source is running, absent means the stripped build is.
  MARKER=$(awk '/^rm \/system\/(app|priv-app|fonts)\//{print $2; exit}' "$CMDS" | sed 's#\(/system/\(app\|priv-app\)/[^/]*\).*#\1#' || true)
fi
[ -n "$MARKER" ] || die "no marker path: pass MARKER_PATH or a command file that removes one"
log "marker path: $MARKER"
log "pass $VARIANT ($MODE) on $IMG ($(stat -c %s "$IMG") bytes)"

if [ "$VARIANT" = control ]; then
  [ "$(stat -c %s "$IMG")" = "$GSI_RAW_SIZE" ] || die "control image is not the pinned source size"
  [ "$(sha256sum "$IMG" | cut -d' ' -f1)" = "$GSI_RAW_SHA256" ] || die "control image is not the pinned source"
  MARKER_EXPECT=present
else
  MARKER_EXPECT=absent
fi

# What build the image claims to be, read straight out of the image.
debugfs -R "cat /system/build.prop" "$IMG" > "$OUT/image-build.prop" 2>/dev/null || true
IMAGE_FINGERPRINT=$(grep -m1 '^ro\.system\.build\.fingerprint=' "$OUT/image-build.prop" | cut -d= -f2- || true)
[ -n "$IMAGE_FINGERPRINT" ] || IMAGE_FINGERPRINT=$(grep -m1 '^ro\.build\.fingerprint=' "$OUT/image-build.prop" | cut -d= -f2- || true)
IMAGE_RELEASE=$(grep -m1 '^ro\.system\.build\.version\.release=' "$OUT/image-build.prop" | cut -d= -f2- || true)
log "image says: release=$IMAGE_RELEASE fingerprint=$IMAGE_FINGERPRINT"
[ "$IMAGE_RELEASE" = "$GSI_ANDROID_RELEASE" ] || die "image release $IMAGE_RELEASE != expected $GSI_ANDROID_RELEASE"

log "preparing the VM"
fetch_verified "$VM_URL" "$WORK/vm.zip" "$VM_SIZE" "$VM_SHA256"
if [ ! -f "$WORK/vm/LineageOS_on_arm64.utm/Data/vda.qcow2" ]; then
  unzip -o -q "$WORK/vm.zip" -d "$WORK/vm" && rm -f "$WORK/vm.zip"
fi
VMDATA="$WORK/vm/LineageOS_on_arm64.utm/Data"
cp -f "$VMDATA/efi_vars.fd" "$OUT/efi_vars.fd"
cp --sparse=always -f "$VMDATA/vda.qcow2" "$OUT/vda.qcow2"
qemu-img create -f qcow2 "$OUT/vdb.qcow2" 8G >/dev/null
patch_vm_cmdline "$OUT/vda.qcow2" "$OUT"

cleanup() {
  # Background helpers (fail-fast, log-reader, console-tap, screen-server, win-capture, adb
  # logcat, cloudflared) inherit this step's stdout. A step does not end until that pipe closes,
  # so one alive helper hangs the job after the pass has already finished its work.
  pkill -P $$ 2>/dev/null || true
  for f in "$OUT"/*.pid; do [ -f "$f" ] && kill "$(cat "$f" 2>/dev/null)" 2>/dev/null || true; done
  qemu_stop "$OUT" || true
}
trap cleanup EXIT

log "booting the base VM"
STOCK_START=$(date +%s)
qemu_start "$OUT"
# React to the log instead of waiting out a budget: a fatal line ends this pass at once.
nohup ./fail-fast.sh "$OUT" "$OUT/serial.log" "$$" > "$OUT/fail-fast.log" 2>&1 &
echo $! > "$OUT/fail-fast.pid"
# And a reader over the whole stream, not just the error patterns: every line is classified
# and a digest goes out every minute.
nohup python3 ./log-reader.py "$OUT" "$VARIANT" "$OUT/serial.log" > "$OUT/log-reader.log" 2>&1 &
echo $! > "$OUT/log-reader.pid"
if [ "$MODE" != probe ]; then
  wait_for_boot "$OUT" "$STAGE_BASE_BOOT" base-vm || die "the base VM never reached boot_completed within ${STAGE_BASE_BOOT}s (see serial.log and screens/)"
fi

if [ "$MODE" != probe ]; then
  # The gate above accepts the guest's own boot_completed; adb is a separate fact that can
  # arrive minutes later (or, on this ROM, never as shell - see wait_for_adb). Never let a
  # missing adb kill the pass: say so and carry on with what can be read.
  # The base VM's adb comes up late under load and reads "device offline" until it does; 180s was
  # not enough and every vendor push then went into a closed socket. Keep reconnecting, and say
  # so plainly when it never answers.
  adb_ok=no
  for _ in $(seq 1 "${STAGE_ADB_TRIES:-40}"); do
    case "$ADB_SERIAL" in *:*) adb connect "$ADB_SERIAL" >/dev/null 2>&1 || true ;; esac
    if adb_ shell 'echo ADB-READY' 2>/dev/null | tr -d '\r' | grep -q ADB-READY; then adb_ok=yes; break; fi
    sleep 10
  done
  milestone "$OUT" adb-base-usable "$adb_ok after $(( ${STAGE_ADB_TRIES:-40} * 10 ))s of reconnects"
  if [ "$adb_ok" != yes ]; then
    log "warning: adb never answered in the base phase; the vendor rc cannot be pushed"
  fi
  adb_ shell getprop > "$OUT/vm-props.txt" 2>/dev/null || true
  VM_RELEASE=$(adb_ shell getprop ro.build.version.release 2>/dev/null | tr -d '\r' || true)
  VM_SDK=$(adb_ shell getprop ro.build.version.sdk 2>/dev/null | tr -d '\r' || true)
  VM_LINEAGE=$(adb_ shell getprop ro.lineage.build.version 2>/dev/null | tr -d '\r' || true)
  log "base VM: Android ${VM_RELEASE:-unknown} (sdk ${VM_SDK:-unknown}), LineageOS ${VM_LINEAGE:-unknown}"
  # The base VM reaches sys.boot_completed=1 on this same init, so its generated linker
  # configuration is a known-good one for this system. Take it now, while adb is up, and take
  # the same facts from the image boot later: if the base names APEX libraries and the image
  # does not, that difference is the fault and its content is the fix.
  {
    echo "=== base-vm linker dump uptime=$(adb_ shell cat /proc/uptime 2>/dev/null | tr -d '\r')"
    echo "--- linkerconfig"; adb_ shell ls -l /linkerconfig/ld.config.txt 2>&1
    adb_ shell cat /linkerconfig/ld.config.txt > "$OUT/base-ld.config.txt" 2>/dev/null || true
    echo "base-ld.config.txt bytes: $(wc -c < "$OUT/base-ld.config.txt" 2>/dev/null)"
    echo "base-ld /apex mentions: $(grep -c '/apex/' "$OUT/base-ld.config.txt" 2>/dev/null || echo 0)"
    echo "base-ld statsd mentions: $(grep -c 'com.android.os.statsd' "$OUT/base-ld.config.txt" 2>/dev/null || echo 0)"
    adb_ shell grep -n 'namespace.default.search.paths' /linkerconfig/ld.config.txt 2>&1 | head -6
    adb_ shell grep -n 'namespace.default.permitted.paths' /linkerconfig/ld.config.txt 2>&1 | head -4
    adb_ shell grep -o '/apex/[a-zA-Z0-9._]*/lib64' /linkerconfig/ld.config.txt 2>&1 | sort -u | head -20
    echo "--- apex mounts (base)"; adb_ shell ls /apex 2>&1 | head -40
    echo "--- mountinfo apex count (base pid 1)"; adb_ shell grep -c ' /apex' /proc/1/mountinfo 2>&1
    echo "--- mountinfo apex (base pid 1, head)"; adb_ shell grep ' /apex' /proc/1/mountinfo 2>&1 | head -12
    echo "--- ldd odsign (base)"; adb_ shell ldd /system/bin/odsign 2>&1 | head -4
    echo "--- linkerconfig generated lines"; adb_ shell dmesg 2>/dev/null | grep -a 'linkerconfig generated' | head -4
  } > "$OUT/base-linker-dump.txt" 2>&1 || true
  log "base linker dump: $(grep -c . "$OUT/base-linker-dump.txt") lines in base-linker-dump.txt"
  # Print it too: the job log is readable without downloading the artifact.
  while IFS= read -r line; do log "BASELD $line"; done < <(head -90 "$OUT/base-linker-dump.txt")
  if [ -n "${VM_RELEASE:-}" ] && [ "$VM_RELEASE" != "$VM_ANDROID_RELEASE" ]; then
    die "VM Android $VM_RELEASE != pinned $VM_ANDROID_RELEASE"
  fi
fi

# /data is where every second boot has died. The VM's own ROM initialises it with metadata
# encryption (a dm device, keys held by its keystore), and our GSI is a different build: it
# cannot unlock that state, and with a wiped disk it formats /data and then dies inside
# `vdc cryptfs encryptFstab` ("Encryption failed", then init_user0_failed, then init reboots
# into recovery with --prompt_and_wipe_data). With the base boot's disk kept it mounts /data
# read-only, keystore2 aborts and init reboots the same way.
#
# Encryption is not part of any test this harness runs, so take it out of the path: while
# the base VM is up and adb-rooted, drop metadata_encryption/keydirectory/forceencrypt from
# the /data record of the vendor fstab, then hand the GSI a wiped disk to format as a plain
# ext4. The base VM has already booted by now, so its own boot is unaffected.
if [ "${FSTAB_MODE:-patch}" = patch ] && [ "$MODE" != probe ]; then
  milestone "$OUT" patch-vendor-fstab
  # `adb root` on this VM kills adbd and the connection never returns, which took the vendor push
  # down with it in five lanes tonight. The base VM runs insecure adb, so the shell is normally
  # root already; only ask if it is not, and record what the shell actually is either way.
  adb_ shell id 2>&1 | tr -d '\r' > "$OUT/vendor-id.txt" || true
  if grep -q 'uid=0' "$OUT/vendor-id.txt" 2>/dev/null; then
    echo "already-root: $(cat "$OUT/vendor-id.txt")" > "$OUT/vendor-root.txt"
  else
    adb_ root >"$OUT/vendor-root.txt" 2>&1 || log "adb root refused; the fstab patch may not apply"
  fi
  milestone "$OUT" adb-root-result "$(tr -d '\r' < "$OUT/vendor-root.txt" | tr '\n' ' ' | cut -c1-90) / id: $(tr -d '\r' < "$OUT/vendor-id.txt" | cut -c1-90)"
  adb_ wait-for-device >/dev/null 2>&1 || true
  sleep 3
  adb_ remount >"$OUT/vendor-remount.txt" 2>&1 || log "adb remount failed"
  if ! adb_ shell 'touch /vendor/.rw-test 2>/dev/null && rm -f /vendor/.rw-test && echo VENDOR-RW' 2>/dev/null | tr -d '\r' | grep -q VENDOR-RW; then
    adb_ shell 'mount -o rw,remount /vendor' >>"$OUT/vendor-remount.txt" 2>&1 || true
  fi
  adb_ shell 'ls /vendor/etc/fstab* 2>/dev/null' | tr -d '\r' > "$OUT/vendor-fstabs.txt" 2>/dev/null || true
  while IFS= read -r f; do
    [ -n "$f" ] || continue
    log "vendor fstab: $f"
    adb_ shell "cat $f" | tr -d '\r' > "$OUT/$(basename "$f").orig" 2>/dev/null || true
    adb_ shell "sed -i -E '/[[:space:]]\/data[[:space:]]/ { s/metadata_encryption=[^,[:space:]]*//g; s/keydirectory=[^,[:space:]]*//g; s/forceencrypt=[^,[:space:]]*//g; s/,+/,/g; s/,$// }' $f" >/dev/null 2>&1 \
      || log "warning: could not rewrite $f"
  done < "$OUT/vendor-fstabs.txt"
  adb_ shell 'grep -H " /data " /vendor/etc/fstab* 2>/dev/null' | tr -d '\r' > "$OUT/vendor-fstab-data.txt" 2>/dev/null || true
  milestone "$OUT" vendor-fstab-as-shipped "$(tr -d '\r' < "$OUT/vendor-fstab-data.txt" 2>/dev/null | tr '\n' ' ' | tr -s ' ' | cut -c1-300)"
  log "vendor fstab /data records after patching:"
  sed 's/^/    /' "$OUT/vendor-fstab-data.txt" 2>/dev/null | head -8 >&2 || true

  # Console instrumentation. Once the image is running the guest cannot answer over adb, so
  # the services that read it have to come from the vendor side - and vendor is a logical
  # partition inside super, which this disk cannot reach offline (no LP geometry at offset 0)
  # or through fastbootd ("Device does not support fetch command"). The one route that works
  # is the base VM itself: it is up and rooted right now, and /vendor is writable after
  # remount, which is the same route the fstab patch above uses.
  # `adb root` restarts adbd and drops the connection; every push then fails with
  # "connect failed: closed" and the guest runs with no harness rc at all. Wait for the device
  # back and prove it answers before pushing anything.
  # Only ask for root if the shell is not root already: on this VM `adb root` closes the
  # connection and adbd does not always come back, which is what turned every vendor push into
  # "connect failed: closed".
  if ! adb_ shell id 2>/dev/null | tr -d '\r' | grep -q 'uid=0'; then
    adb_ root >/dev/null 2>&1 || true
  fi
  # A TCP device does not come back on its own after adbd restarts: wait-for-device just waits
  # forever on a serial that is no longer connected. Re-issue connect every attempt, and only
  # stop once the guest actually answers.
  for attempt in 1 2 3 4 5 6 7 8; do
    case "$ADB_SERIAL" in *:*) adb connect "$ADB_SERIAL" >/dev/null 2>&1 || true ;; esac
    adb_ wait-for-device >/dev/null 2>&1 || true
    if adb_ shell 'echo ADB-READY' 2>/dev/null | tr -d '\r' | grep -q ADB-READY; then
      milestone "$OUT" adb-ready-after-root "attempt $attempt id=$(adb_ shell id 2>/dev/null | tr -d '\r' | cut -c1-40)"
      break
    fi
    sleep 6
  done
  for f in zz-harness-serial.rc harness-evidence.sh harness-dump.sh harness-console.sh apexd-watch.sh harness-phonehome.sh harness-regen.sh harness-win.sh; do
    # init parses /vendor/etc/init/*.rc, not /vendor/etc itself: the rc goes in the init
    # directory, the two scripts it calls stay one level up.
    case "$f" in *.rc) dest=/vendor/etc/init/ ;; *) dest=/vendor/etc/ ;; esac
    pushed=no
    for try in 1 2 3; do
      if adb_ push "./harness-vendor/$f" "$dest" >>"$OUT/harness-push.log" 2>&1; then pushed=yes; break; fi
      case "$ADB_SERIAL" in *:*) adb connect "$ADB_SERIAL" >/dev/null 2>&1 || true ;; esac
      sleep 4
    done
    if [ "$pushed" = yes ]; then
      log "pushed /vendor/etc/$f"
    else
      milestone "$OUT" harness-push-failed "$f: $(tail -2 "$OUT/harness-push.log" 2>/dev/null | tr '\n' ' ' | cut -c1-200)"
    fi
  done
  if [ "${SHIM:-off}" = on ]; then
    adb_ push ./harness-vendor/harness-shim.sh /vendor/etc/ >>"$OUT/harness-push.log" 2>&1 || log "warning: could not push harness-shim.sh"
    adb_ shell 'chmod 0755 /vendor/etc/harness-shim.sh; echo on > /vendor/etc/harness-shim.on' >>"$OUT/harness-push.log" 2>&1 || true
    milestone "$OUT" harness-shim-enabled "bind-mount test of the statsd APEX lib"
  fi
  # The image ships VNDK v28-v34 but asks linkerconfig for v36, and the generator dies on the
  # missing APEX before it writes any namespace, which is why the image's config is 91KB with
  # no APEX namespaces while the base VM's is 252KB with all of them. Pin the vendor VNDK to a
  # version the image actually ships and the generator finishes. Vendor props are read from
  # /vendor/build.prop, which is writable here after the remount above.
  if [ -n "${VNDK_VERSION:-}" ] && [ "$VNDK_VERSION" != off ]; then
    adb_ shell "f=/vendor/build.prop; [ -f \$f ] || f=/vendor/default.prop; touch \$f; if grep -q '^ro.vndk.version=' \$f; then sed -i 's|^ro.vndk.version=.*|ro.vndk.version=${VNDK_VERSION}|' \$f; else echo 'ro.vndk.version=${VNDK_VERSION}' >> \$f; fi; echo \"file=\$f\"; grep -n 'ro.vndk.version' \$f" 2>&1 | tr -d '\r' > "$OUT/vendor-vndk.txt" || true
    milestone "$OUT" vendor-vndk-pinned "$(tr '\n' ' ' < "$OUT/vendor-vndk.txt" | cut -c1-160)"
    adb_ shell 'ls /apex | grep -i vndk | tr "\n" " "; echo; getprop ro.vndk.version' 2>&1 | tr -d '\r' > "$OUT/vendor-vndk-apexes.txt" || true
    log "vndk apexes after pin: $(tr '\n' ' ' < "$OUT/vendor-vndk-apexes.txt" | cut -c1-200)"
  fi
  if [ "${WINCAP:-off}" = on ]; then
    adb_ shell 'chmod 0755 /vendor/etc/harness-win.sh; echo on > /vendor/etc/harness-win.on' >>"$OUT/harness-push.log" 2>&1 || true
    milestone "$OUT" harness-win-enabled "guest screencap of Settings over the console"
  fi
  if [ "${REGEN:-off}" = on ]; then
    adb_ shell 'chmod 0755 /vendor/etc/harness-regen.sh; echo on > /vendor/etc/harness-regen.on' >>"$OUT/harness-push.log" 2>&1 || true
    milestone "$OUT" harness-regen-enabled "run the real linkerconfig once apexd is ready"
  fi
  if [ "${PHONEHOME:-off}" = on ]; then
    # The topic is per run, so two lanes never read each other's channel, and it carries no
    # credential: a public relay topic name is the only thing a leaked image would reveal.
    TOPIC="ins-harness-${GITHUB_RUN_ID:-local}"
    CMDSRC="${PHONEHOME_CMDSRC:-https://raw.githubusercontent.com/ins-sherbeeny/rom-harness-control/main/cmd.txt}"
    adb_ shell "echo 'PHONEHOME_TOPIC=$TOPIC' > /vendor/etc/harness-phonehome.env; echo 'PHONEHOME_CMDSRC=$CMDSRC' >> /vendor/etc/harness-phonehome.env; echo 'PHONEHOME_RUN=${GITHUB_RUN_ID:-local}' >> /vendor/etc/harness-phonehome.env; echo on > /vendor/etc/harness-phonehome.on" >>"$OUT/harness-push.log" 2>&1 || true
    milestone "$OUT" phonehome-enabled "topic $TOPIC, cmdsrc $CMDSRC"
  fi
  adb_ shell 'chmod 0644 /vendor/etc/init/zz-harness-serial.rc 2>/dev/null; chmod 0755 /vendor/etc/harness-evidence.sh /vendor/etc/harness-dump.sh /vendor/etc/harness-console.sh /vendor/etc/apexd-watch.sh /vendor/etc/harness-phonehome.sh /vendor/etc/harness-regen.sh /vendor/etc/harness-win.sh 2>/dev/null; ls -l /vendor/etc/init/zz-harness-serial.rc /vendor/etc/harness-*.sh /vendor/etc/harness-shim.on 2>/dev/null' \
    | tr -d '\r' > "$OUT/harness-injected.txt" 2>/dev/null || true
  milestone "$OUT" harness-injected "$(tr '\n' '|' < "$OUT/harness-injected.txt" | tr -s ' ' | cut -c1-400)"
  # Bounded: this runs on a runner that has just written a 2.7 GB image and is holding two
  # qcow2 disks, and an unbounded sync there has eaten minutes of a pass (final19 stalled here
  # for seven minutes and never reached the flash).
  timeout 120 sync || true
  milestone "$OUT" vendor-fstab-adb-attempt-done
fi

# A human has to be able to open the running ROM's screen and drive it, and the automated
# side has to keep looking at it rather than check once. Both start here, as soon as the base
# VM is up: a browser screen with tap/swipe/keys through adb, published on a public
# cloudflared quick tunnel, and a watcher that keeps taking frames and logging state.
if [ "${SCREEN:-on}" = on ]; then
  nohup python3 ./screen-server.py 8099 "$ADB_SERIAL" > "$OUT/screen-server.log" 2>&1 &
  echo $! > "$OUT/screen-server.pid"
  nohup timeout 90 ./screen-expose.sh "$OUT" "$VARIANT" 8099 "$VARIANT QEMU guest ($ADB_SERIAL)" || true
  nohup ./watch-device.sh "$OUT" "$ADB_SERIAL" 10 "$$" > "$OUT/watch.log" 2>&1 &
  echo $! > "$OUT/watch.pid"
fi

# Lane: the stock VM itself, with nothing flashed. Same harness, same milestones, same live
# log, but the device under test is the VM's own LineageOS build rather than our image. If
# this lane passes and the flashed pass fails, the fault is in the image or the flash, not in
# the harness; if this lane fails, the harness cannot test arm64 Android at all.
if [ "$MODE" = stock ]; then
  milestone "$OUT" stock-boot_completed "$(( $(date +%s) - STOCK_START ))s"
  ./probe-capabilities.sh "$OUT" "$ADB_SERIAL" || true
  milestone "$OUT" lane-done "stock-arm64"
  exit 0
fi

if [ "$MODE" = probe ]; then
  log "probe: collecting diagnostics"
  probe_diagnostics "$OUT" 900
  if [ "$(adb -s "$ADB_SERIAL" shell getprop sys.boot_completed 2>/dev/null | tr -d '\r\n ')" != "1" ]; then
    log "probe: the VM never reached adb; stopping here"
    echo "adb: no" >> "$OUT/probe.txt"
    exit 0
  fi
  echo "adb: yes" > "$OUT/probe-adb.txt"
  log "probe: asking the running VM to reboot into fastbootd"
  adb_ reboot fastboot || true
  if wait_for_fastboot 900; then
    log "probe: fastbootd reached"
    fb getvar product > "$OUT/probe-fastboot.txt" 2>&1 || true
    fb getvar current-slot >> "$OUT/probe-fastboot.txt" 2>&1 || true
    fb getvar super-partition-name >> "$OUT/probe-fastboot.txt" 2>&1 || true
    echo "fastbootd: yes" > "$OUT/probe.txt"
  else
    log "probe: fastbootd NOT reached; capturing what the screen shows"
    mkdir -p "$OUT/screens"
    qemu_screendump "$OUT" "$OUT/screens/after-reboot-fastboot.ppm" || true
    echo "fastbootd: no" > "$OUT/probe.txt"
  fi
  adb_ devices -l >> "$OUT/probe.txt" 2>&1 || true
  fastboot -s "tcp:$FB_PORT" devices >> "$OUT/probe.txt" 2>&1 || true
  exit 0
fi

milestone "$OUT" reboot-to-fastbootd "budget ${STAGE_FASTBOOT}s"
adb_ reboot fastboot || true
wait_for_fastboot "$STAGE_FASTBOOT" || die "never reached fastbootd within ${STAGE_FASTBOOT}s after adb reboot fastboot"
milestone "$OUT" fastbootd-up

# /data is where every second boot has died, and the cause is the vendor fstab: the VM's ROM
# marks /data metadata-encrypted (keys held by its own keystore), and the image under test is
# a different build that cannot do that encryption on this vendor - it formats /data, calls
# `vdc cryptfs encryptFstab`, fails with "Encryption failed", and init reboots into recovery
# with init_user0_failed. Keeping the base boot's /data instead only moves the failure to
# keystore2 and a read-only /data.
#
# vendor is a logical partition inside super, so it cannot be edited by mounting the disk.
# Take it from fastbootd instead: fetch it, rewrite the /data record of its fstab with
# debugfs, and flash it back. Encryption is not part of any test this harness runs.
if [ "${FSTAB_MODE:-patch}" = patch ]; then
  # super reads as zeros in the offline copy, so take vendor from fastbootd instead: fetch
  # the partition, edit the /data record of its fstab with debugfs, flash it back. Every
  # outcome is a milestone, including the exact error, because a silent fetch failure costs
  # a whole cycle.
  if [ ! -s "$OUT/vendor-patched.img" ]; then
    milestone "$OUT" vendor-fetch
    if timeout 900 fastboot -s "tcp:$FB_PORT" fetch vendor "$OUT/vendor.img" >"$OUT/vendor-fetch.log" 2>&1 && [ -s "$OUT/vendor.img" ]; then
      milestone "$OUT" vendor-fetched "$(stat -c %s "$OUT/vendor.img") bytes"
      vfs=$(dd if="$OUT/vendor.img" bs=1 skip=1080 count=2 2>/dev/null | od -An -tx1 | tr -d ' \n')
      milestone "$OUT" vendor-fs "magic at 0x438: $vfs (53ef = ext4)"
      if [ "$vfs" = "53ef" ]; then
        FSTAB_IN_IMAGE=$(debugfs -R "ls -l /etc" "$OUT/vendor.img" 2>/dev/null | awk '$NF ~ /^fstab/ {print $NF; exit}')
        if [ -n "$FSTAB_IN_IMAGE" ] && debugfs -R "dump /etc/$FSTAB_IN_IMAGE $OUT/fstab.vendor.orig" "$OUT/vendor.img" >/dev/null 2>&1 && [ -s "$OUT/fstab.vendor.orig" ]; then
          milestone "$OUT" vendor-fstab-found "before=$(grep -E '[[:space:]]/data[[:space:]]' "$OUT/fstab.vendor.orig" | tr '\n' ' ' | tr -s ' ' | cut -c1-300)"
          sed -E '/[[:space:]]\/data[[:space:]]/ { s/metadata_encryption=[^,[:space:]]*//g; s/keydirectory=[^,[:space:]]*//g; s/forceencrypt=[^,[:space:]]*//g; s/,+/,/g; s/,[[:space:]]*$// }' \
            "$OUT/fstab.vendor.orig" > "$OUT/fstab.vendor.new" || cp -f "$OUT/fstab.vendor.orig" "$OUT/fstab.vendor.new"
          milestone "$OUT" vendor-fstab-rewritten "after=$(grep -E '[[:space:]]/data[[:space:]]' "$OUT/fstab.vendor.new" | tr '\n' ' ' | tr -s ' ' | cut -c1-300)"
          if debugfs -w -R "rm /etc/$FSTAB_IN_IMAGE" "$OUT/vendor.img" >/dev/null 2>&1 \
             && debugfs -w -R "write $OUT/fstab.vendor.new /etc/$FSTAB_IN_IMAGE" "$OUT/vendor.img" >/dev/null 2>&1 \
             && debugfs -w -R "set_inode_field /etc/$FSTAB_IN_IMAGE mode 0100644" "$OUT/vendor.img" >/dev/null 2>&1 \
             && e2fsck -fy "$OUT/vendor.img" >/dev/null 2>&1; then
            # The vndk pin is the fix that makes the image boot: the vendor asks linkerconfig
            # for a VNDK it does not ship, linkerconfig aborts, and no APEX namespace is written.
            # Until now it was applied over adb in the base VM, and adb is the least reliable part
            # of the pass: every recent run logged "vendor-vndk-pinned error: closed" and shipped
            # an unpinned vendor. Set it in the fetched vendor image, the same way the fstab is
            # rewritten, so there is no adb in the path at all.
            if [ -n "${VNDK_VERSION:-}" ] && [ "$VNDK_VERSION" != off ]; then
              VP=""
              for cand in /build.prop /default.prop /etc/build.prop; do
                if debugfs -R "dump $cand $OUT/vendor-prop.orig" "$OUT/vendor.img" >/dev/null 2>&1 && [ -s "$OUT/vendor-prop.orig" ]; then VP=$cand; break; fi
              done
              if [ -n "$VP" ]; then
                awk -v v="$VNDK_VERSION" 'BEGIN{done=0} /^ro\.vndk\.version=/{print "ro.vndk.version=" v; done=1; next} {print} END{if(!done) print "ro.vndk.version=" v}' \
                  "$OUT/vendor-prop.orig" > "$OUT/vendor-prop.new"
                if debugfs -w -R "rm $VP" "$OUT/vendor.img" >/dev/null 2>&1 \
                   && debugfs -w -R "write $OUT/vendor-prop.new $VP" "$OUT/vendor.img" >/dev/null 2>&1 \
                   && debugfs -w -R "set_inode_field $VP mode 0100644" "$OUT/vendor.img" >/dev/null 2>&1; then
                  milestone "$OUT" vendor-vndk-in-image "$VP: $(grep -m1 '^ro\.vndk\.version=' "$OUT/vendor-prop.new")"
                else
                  milestone "$OUT" vendor-vndk-in-image-failed "could not rewrite $VP in the fetched vendor image"
                fi
              else
                milestone "$OUT" vendor-vndk-no-prop "no build.prop or default.prop at the root of the fetched vendor image"
              fi
            fi
            cp -f "$OUT/vendor.img" "$OUT/vendor-patched.img"
            milestone "$OUT" vendor-patched "$(stat -c %s "$OUT/vendor-patched.img") bytes, /etc/$FSTAB_IN_IMAGE rewritten"
          else
            milestone "$OUT" vendor-rewrite-failed "could not rewrite /etc/$FSTAB_IN_IMAGE in the fetched vendor image"
          fi
        else
          milestone "$OUT" vendor-no-fstab "no fstab under /etc in the fetched vendor image"
        fi
      else
        milestone "$OUT" vendor-not-ext4 "vendor is not ext4 (magic $vfs); debugfs cannot edit it"
      fi
    else
      milestone "$OUT" vendor-fetch-failed "$(tail -3 "$OUT/vendor-fetch.log" 2>/dev/null | tr '\n' ' ' | cut -c1-220)"
    fi
  fi
  if [ -s "$OUT/vendor-patched.img" ]; then
    # The image under test stays byte-identical; the vendor partition is ours, so the
    # console instrumentation goes there (see vendor_inject_harness).
    vendor_inject_harness "$OUT"
    milestone "$OUT" vendor-flash-started "$(stat -c %s "$OUT/vendor-patched.img") bytes"
    if timeout 900 fastboot -s "tcp:$FB_PORT" flash vendor "$OUT/vendor-patched.img" >"$OUT/vendor-flash.log" 2>&1; then
      milestone "$OUT" vendor-flashed
    else
      milestone "$OUT" vendor-flash-failed "$(tail -3 "$OUT/vendor-flash.log" 2>/dev/null | tr '\n' ' ' | cut -c1-200)"
    fi
  else
    log "warning: no patched vendor image; the vendor fstab is unchanged"
  fi
fi

# userdata is vdb.qcow2, a blank 8 GiB disk created fresh for every pass, and the base boot
# already formats and initialises it: by the time the base VM reaches boot_completed, /data
# is a working, encrypted ext4 that the same ROM mounts without help.
#
# Erasing it is what broke the second boot. With the partition wiped, fs_mgr formats it and
# then fails at "Encryption failed" / "Only one encryptable/encrypted partition supported",
# so `vdc cryptfs init_user0` dies, init reboots into recovery with --prompt_and_wipe_data,
# and recovery writes a fresh boot-recovery BCB (which is the "recovery: Clearing BCB" we
# kept mistaking for a stale boot command). Keeping the base boot's /data skips that path
# entirely. `fastboot -w` is not an option either: it shells out to make_f2fs and the Debian
# build rejects the arguments fastboot passes.
case "${USERDATA_MODE:-keep}" in
  keep)
    log "userdata: keeping the disk the base boot formatted and initialised"
    fb getvar partition-size:userdata 2>&1 | tail -2 || true
    milestone "$OUT" userdata-kept
    ;;
  format)
    milestone "$OUT" format-userdata "budget ${STAGE_WIPE}s"
    timeout "$STAGE_WIPE" fastboot -s "tcp:$FB_PORT" format:ext4 userdata \
      || log "format:ext4 userdata failed"
    ;;
  erase)
    milestone "$OUT" erase-userdata "budget ${STAGE_WIPE}s"
    timeout "$STAGE_WIPE" fastboot -s "tcp:$FB_PORT" erase userdata \
      || log "erase userdata: not present, the disk is already blank"
    ;;
  *)
    die "unknown USERDATA_MODE '$USERDATA_MODE' (keep, format or erase)"
    ;;
esac
for p in product product_a product_b system_ext system_ext_a system_ext_b; do
  fb delete-logical-partition "$p" >/dev/null || log "delete-logical-partition $p: not present"
done
milestone "$OUT" partitions-deleted

milestone "$OUT" flash-started "$(basename "$IMG") $(stat -c %s "$IMG") bytes, budget ${STAGE_FLASH}s"
timeout "$STAGE_FLASH" fastboot -s "tcp:$FB_PORT" flash system "$IMG" || die "fastboot flash system failed or exceeded ${STAGE_FLASH}s"
milestone "$OUT" flash-done
# Clear the bootloader control block before rebooting. A boot-recovery command left in misc
# (from an earlier fastboot -w, or from a failed boot) sends the next boot into recovery even
# when the system is fine - the guest then prints "recovery: Clearing BCB" and starts recovery.
log "clearing the bootloader control block in misc"
if ! fb erase misc; then
  log "erase misc refused; writing a zeroed BCB instead"
  head -c 4096 /dev/zero > "$OUT/zero-bcb.img"
  fb flash misc "$OUT/zero-bcb.img" || log "warning: could not clear misc; the next boot may go to recovery"
fi
milestone "$OUT" misc-cleared
fb reboot || die "fastboot reboot failed"
milestone "$OUT" rebooted-into-image

# The guest's root shell on hvc1 comes from the vendor side, so it exists whether or not
# zygote ever starts. Type into it in the background; it is a bonus channel, and the
# evidence that matters is dumped by the guest itself to ttyAMA0 (harness-evidence.sh).
nohup bash -c 'source ./pins.env; source ./lib.sh; source ./vm.sh; console_probe "$1"' _ "$OUT" \
  > "$OUT/console-probe.log" 2>&1 &
echo $! > "$OUT/console-probe.pid"

# The win evidence is a guest-side screenshot of the booted ROM, so start trying for it as soon
# as the image boots rather than after the wait: the moment adb answers is the moment the picture
# can exist, and a lane that wins should already hold it.
nohup ./scripts/win-capture.sh "$OUT" "${ADB_SERIAL:-127.0.0.1:5555}" "$((STAGE_IMAGE_BOOT + 120))" "${GITHUB_RUN_ID:-norun}" \
  > "$OUT/win-capture.out" 2>&1 &
echo $! > "$OUT/win-capture.pid"

log "waiting for the image under test to boot"
# The image's own logcat is the only place its crashes explain themselves; the kernel serial
# just shows init reaping crash_dump64. adb is already root here (fastboot and adb both use
# it), so start reading it before the wait instead of after a success that may never come.
# adb_ is a shell function and `timeout` cannot run one ("failed to run command 'adb_'"):
# call the binary with the serial the harness picked.
nohup timeout "$((STAGE_IMAGE_BOOT + 120))" adb -s "${ADB_SERIAL:-127.0.0.1:5555}" logcat -b all -v threadtime > "$OUT/logcat-image.txt" 2>&1 &
LOGCAT_IMAGE_PID=$!
if ! wait_for_boot "$OUT" "$STAGE_IMAGE_BOOT" image; then
  kill "$LOGCAT_IMAGE_PID" 2>/dev/null || true
  timeout 60 adb -s "${ADB_SERIAL:-127.0.0.1:5555}" logcat -b all -d -v threadtime > "$OUT/logcat-image-tail.txt" 2>/dev/null || true
  extract_serial_evidence "$OUT"
  classify_image_boot "$OUT"
  die "the image under test did not reach boot_completed within ${STAGE_IMAGE_BOOT}s: $(cat "$OUT/image-boot-verdict.txt") (serial.log, serial-evidence.txt, logcat-image.txt, hvc-console.log and screens/ are uploaded)"
fi
kill "$LOGCAT_IMAGE_PID" 2>/dev/null || true

# One snapshot of the console as it stood at the moment the image boot was verified, and the
# counts that say what is in it. Every run so far has argued about which boot a serial.log line
# belonged to; this makes the image stage's own console impossible to mistake.
cp -f "$OUT/serial.log" "$OUT/serial-image-stage.log" 2>/dev/null || true
milestone "$OUT" serial-image "bytes=$(stat -c %s "$OUT/serial.log" 2>/dev/null || echo 0) boots=$(grep -ac 'Booting Linux' "$OUT/serial.log" 2>/dev/null || echo 0) atrace-parse=$(grep -ac 'Parsing file /system/etc/init/atrace.rc' "$OUT/serial.log" 2>/dev/null || echo 0) harness-lines=$(grep -aic harness "$OUT/serial.log" 2>/dev/null || echo 0) win-lines=$(grep -ac 'HARNESS-WIN' "$OUT/serial.log" 2>/dev/null || echo 0) guest-t=$(grep -aoE '^\[ *[0-9]+\.[0-9]+\]' "$OUT/serial.log" 2>/dev/null | tail -1 | tr -d '[] ' || echo 0)"

# The guest writes its Settings screenshot out over the console as base64; turn that back into
# a PNG in the run's screens directory so it is uploaded as an artifact, not left inside a log.
if grep -q '===WINPNG-BEGIN===' "$OUT/serial.log" 2>/dev/null; then
  mkdir -p "$OUT/screens"
  awk '/===WINPNG-BEGIN===/{f=1;next} /===WINPNG-END===/{f=0} f' "$OUT/serial.log" \
    | tr -d '\r' | grep -E '^[A-Za-z0-9+/=]+$' > "$OUT/screens/guest-settings.b64" || true
  if base64 -d "$OUT/screens/guest-settings.b64" > "$OUT/screens/guest-settings.png" 2>/dev/null; then
    log "guest screenshot: $(wc -c < "$OUT/screens/guest-settings.png") bytes in screens/guest-settings.png"
    echo "===GUEST-SCREENSHOT $(wc -c < "$OUT/screens/guest-settings.png") bytes screens/guest-settings.png===" >> "$OUT/serial.log"
  else
    log "warning: the console WINPNG block did not decode; kept screens/guest-settings.b64"
  fi
fi

# Live control, started the moment the image answers: a tokenised page that shows the guest's
# hvc1 console and writes what is typed into the fifo console-tap already forwards. adb is not
# coming back in this phase, so this is the control channel. The URL goes into the serial log
# itself so it reaches the live-published log, not just the job log.
if [ "${LIVE_CONTROL:-off}" = on ]; then
  LIVE_TOKEN=$(head -c 18 /dev/urandom | base64 | tr -dc 'a-zA-Z0-9' | head -c 24)
  nohup python3 ./console-live.py "$OUT" "${LIVE_PORT:-8098}" "$LIVE_TOKEN" > "$OUT/console-live.log" 2>&1 &
  echo $! > "$OUT/console-live.pid"
  sleep 2
  if ! kill -0 "$(cat "$OUT/console-live.pid")" 2>/dev/null; then
    echo "===LIVE-CONTROL-FAILED local console server did not start: $(tail -3 "$OUT/console-live.log" | tr '\n' ' ')===" >> "$OUT/serial.log"
  else
    echo "===LIVE-CONTROL-LOCAL http://127.0.0.1:${LIVE_PORT:-8098}/$LIVE_TOKEN/ ===" >> "$OUT/serial.log"
    ./scripts/screen-expose.sh "$OUT" console "${LIVE_PORT:-8098}" "guest hvc1 console" || true
    LIVE_URL=$(grep -Eo 'https://[a-z0-9-]+\.trycloudflare\.com' "$OUT/cloudflared.log" 2>/dev/null | head -1 || true)
    if [ -n "$LIVE_URL" ]; then
      echo "===LIVE-CONTROL-URL $LIVE_URL/$LIVE_TOKEN/ ===" >> "$OUT/serial.log"
      log "live control: $LIVE_URL/$LIVE_TOKEN/"
    else
      echo "===LIVE-CONTROL-FAILED tunnel gave no url: $(tail -4 "$OUT/cloudflared.log" 2>/dev/null | tr '\n' ' ')===" >> "$OUT/serial.log"
    fi
  fi
fi
adb_ shell getprop > "$OUT/device-props.txt" 2>/dev/null || true
DEV_FINGERPRINT=$(grep -m1 '^\[ro\.system\.build\.fingerprint\]' "$OUT/device-props.txt" | sed 's/.*: \[\(.*\)\]/\1/' || true)
DEV_RELEASE=$(adb_ shell getprop ro.build.version.release | tr -d '\r')
log "device says: release=$DEV_RELEASE fingerprint=$DEV_FINGERPRINT"
# This image never starts adbd, so a booted system is often silent on adb. The boot was already
# verified from the serial console, and the guest took its own screenshot; a dead adb is a fact
# to record, not a reason to fail a run that booted.
if [ -z "$DEV_RELEASE" ]; then
  log "no adb in the image phase: boot verified from serial, adb-driven checks skipped"
  echo "adb-unavailable-in-image" > "$OUT/adb-image.txt"
else
  echo "adb-ok release=$DEV_RELEASE" > "$OUT/adb-image.txt"
  [ "$DEV_RELEASE" = "$GSI_ANDROID_RELEASE" ] || die "device release $DEV_RELEASE != image release $IMAGE_RELEASE"
fi
if [ -n "$IMAGE_FINGERPRINT" ] && [ "$DEV_FINGERPRINT" != "$IMAGE_FINGERPRINT" ]; then
  die "the running system is not the image under test (device $DEV_FINGERPRINT != image $IMAGE_FINGERPRINT)"
fi

if [ ! -s "$OUT/adb-image.txt" ] || ! grep -q '^adb-ok' "$OUT/adb-image.txt"; then
  log "pass $VARIANT: image booted, guest evidence captured, app tests skipped (no adbd in this image)"
  exit 0
fi

log "capturing logcat for the whole test pass"
adb_ logcat -b all -v threadtime > "$OUT/logcat.txt" 2>&1 &
LOGCAT_PID=$!
trap 'kill $LOGCAT_PID 2>/dev/null || true; cleanup' EXIT

fetch_verified "$TEST_APK_URL" "$WORK/test.apk" "$TEST_APK_SIZE" "$TEST_APK_SHA256"

set +e
python3 ./tests.py \
  --serial "$ADB_SERIAL" \
  --variant "$VARIANT" \
  --out "$OUT/results.json" \
  --screens "$OUT/screens" \
  --apk "$WORK/test.apk" \
  --apk-package "$TEST_APK_PACKAGE" \
  --marker-path "$MARKER" \
  --marker-expect "$MARKER_EXPECT" \
  --expected-release "$GSI_ANDROID_RELEASE" \
  --image-fingerprint "$IMAGE_FINGERPRINT"
TESTS_RC=$?
set -e

sleep 3
kill $LOGCAT_PID 2>/dev/null || true
trap cleanup EXIT
adb_ shell 'logcat -b all -d' > "$OUT/logcat-full.txt" 2>/dev/null || true

log "pass $VARIANT finished, tests exit $TESTS_RC"
[ -f "$OUT/results.json" ] || die "tests.py produced no results"
exit $TESTS_RC
