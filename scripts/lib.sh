#!/usr/bin/env bash
# Shared helpers. Source after pins.env.
set -euo pipefail

log() { printf '%s %s\n' "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" "$*" >&2; }
die() { log "FAIL: $*"; exit 1; }

WORK="${ROM_WORK:-${RUNNER_TEMP:-/tmp}/romtest}"
mkdir -p "$WORK"

verify_file() { # path size sha256
  local p=$1 want_size=$2 want_sha=$3 as ah
  [ -f "$p" ] || die "missing $p"
  as=$(stat -c %s "$p")
  [ "$as" = "$want_size" ] || die "size mismatch for $p: got $as want $want_size"
  ah=$(sha256sum "$p" | cut -d' ' -f1)
  [ "$ah" = "$want_sha" ] || die "sha256 mismatch for $p: got $ah want $want_sha"
  log "verified $(basename "$p"): $as bytes, sha256 $ah"
}

fetch_verified() { # url path size sha256
  local url=$1 path=$2 size=$3 sha=$4
  if [ -f "$path" ] && [ "$(stat -c %s "$path")" = "$size" ] \
     && [ "$(sha256sum "$path" | cut -d' ' -f1)" = "$sha" ]; then
    log "already have $(basename "$path"), verified"
    return 0
  fi
  log "downloading $url"
  curl -fL --retry 6 --retry-delay 5 --retry-all-errors --connect-timeout 20 -o "$path.part" "$url" \
    || die "download failed: $url"
  mv "$path.part" "$path"
  verify_file "$path" "$size" "$sha"
}

HW_TIMEOUT_MULTIPLIER="${HW_TIMEOUT_MULTIPLIER:-10}"

# Slow hosts (TCG, one core) make Android's watchdog kill system_server before it can
# register its services. The guest's kernel cmdline comes from the ESP's GRUB, and the
# VM ships a knob block in the persist grubenv. Patch both before the first boot:
#   - androidboot.hw_timeout_multiplier multiplies every Android watchdog and service
#     timeout (this is what Cuttlefish and the emulator use on slow hosts).
#   - android_insecure_adb=1 starts adbd without authentication, so adb and logcat are
#     reachable even while the system is unhealthy.
# Best effort: a VM we cannot patch still boots, just with the shipped timeouts.
patch_vm_cmdline() { # path/to/vda.qcow2
  local disk=$1 nbd=/dev/nbd0 p espdev="" persistdev=""
  sudo modprobe nbd max_part=16 2>/dev/null || true
  if ! sudo qemu-nbd -c "$nbd" "$disk" 2>/dev/null; then
    log "warning: could not attach $disk to $nbd; leaving the guest cmdline as shipped"
    return 0
  fi
  sleep 2
  sudo partprobe "$nbd" 2>/dev/null || true
  sleep 1
  espdev="${nbd}p1"
  for p in "${nbd}"p*; do
    [ -b "$p" ] || continue
    if sudo blkid -o value -s LABEL "$p" 2>/dev/null | grep -qi '^PERSIST$'; then
      persistdev=$p
    fi
  done
  sudo mkdir -p /mnt/esp /mnt/persist
  if sudo mount -o rw "$espdev" /mnt/esp 2>/dev/null; then
    if [ -f /mnt/esp/boot/grub/grub.cfg ]; then
      if grep -q hw_timeout_multiplier /mnt/esp/boot/grub/grub.cfg; then
        log "ESP grub.cfg already carries hw_timeout_multiplier"
      else
        sudo cp /mnt/esp/boot/grub/grub.cfg /mnt/esp/boot/grub/grub.cfg.orig
        sudo sed -i "s|^\([[:space:]]*\)set kernel_cmdline_dynamic=[[:space:]]*$|\1set kernel_cmdline_dynamic=\" androidboot.hw_timeout_multiplier=${HW_TIMEOUT_MULTIPLIER}\"|" /mnt/esp/boot/grub/grub.cfg
        if grep -q hw_timeout_multiplier /mnt/esp/boot/grub/grub.cfg; then
          log "patched ESP grub.cfg: androidboot.hw_timeout_multiplier=${HW_TIMEOUT_MULTIPLIER}"
        else
          log "warning: grub.cfg patch did not apply; the guest keeps its shipped timeouts"
        fi
      fi
    fi
    sudo umount /mnt/esp
  else
    log "warning: could not mount the ESP at $espdev"
  fi
  if [ -n "$persistdev" ] && sudo mount -o rw "$persistdev" /mnt/persist 2>/dev/null; then
    if [ -f /mnt/persist/grubenv ]; then
      sudo sed -i 's/^android_insecure_adb=0/android_insecure_adb=1/' /mnt/persist/grubenv || true
      log "persist grubenv: $(sudo grep -c '^android_insecure_adb=1' /mnt/persist/grubenv) line(s) insecure_adb=1"
    fi
    sudo umount /mnt/persist
  fi
  # Detach and wait for the lock to go away: qemu-nbd releases the qcow2 asynchronously, and
  # starting QEMU while it still holds the write lock kills the boot with "Failed to get
  # write lock". The block device's pid file disappearing is the signal that it is gone.
  sudo qemu-nbd -d "$nbd" >/dev/null 2>&1 || true
  local i
  for i in $(seq 1 60); do
    [ -e "/sys/block/$(basename "$nbd")/pid" ] || break
    sleep 1
  done
  if [ -e "/sys/block/$(basename "$nbd")/pid" ]; then
    log "warning: $nbd still attached after 60s; forcing disconnect"
    sudo qemu-nbd -d "$nbd" >/dev/null 2>&1 || true
    sleep 5
  fi
  log "detached $nbd from $(basename "$disk")"
  return 0
}

ext4_stat() { # image key
  debugfs -R stats "$1" 2>/dev/null | awk -F: -v k="$2" '$1 ~ k {gsub(/[ \t]/,"",$2); print $2; exit}'
}

dump_tree() { # image outdir
  rm -rf "$2"
  mkdir -p "$2"
  debugfs -R "rdump / $2" "$1" > "$2.rdump.log" 2>&1
}

tree_paths() { ( cd "$1" && find . -mindepth 1 | LC_ALL=C sort ); }

tree_file_hashes() { ( cd "$1" && find . -type f -print0 | xargs -0 -r sha256sum | LC_ALL=C sort -k2 ); }
