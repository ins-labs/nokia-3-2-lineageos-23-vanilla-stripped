#!/usr/bin/env bash
# QEMU control for the LineageOS 23.2 arm64 virtio VM, headless, software emulation.
# Sourced by run-pass.sh; assumes pins.env and lib.sh are loaded.

# adb finds a QEMU VM on ports 5554/5555 as emulator-5554 by itself; connecting to
# 127.0.0.1:5555 as well leaves two transports fighting over the same adbd. Prefer the
# emulator transport when it exists.
ADB_SERIAL="127.0.0.1:5555"

adb_pick_serial() {
  local list
  list=$(adb devices 2>/dev/null | awk 'NR>1 && NF{print $1}')
  if printf '%s\n' "$list" | grep -qx 'emulator-5554'; then
    ADB_SERIAL="emulator-5554"
  else
    adb connect 127.0.0.1:5555 >/dev/null 2>&1 || true
    ADB_SERIAL="127.0.0.1:5555"
  fi
  echo "$ADB_SERIAL"
}
# Read only after a fresh post-flash guest sample reports its ADB service and USB ready.
# Both local aliases may enumerate while only one can run a shell, so test both each round.
#
# The guest sample is a preference with a grace period, not a precondition. Run 50992072790 read
# nothing over adb and died on identity with an empty device string, and the reason was not a dead
# transport: the only writer of "HARNESS-ADB phase=monitor" is harness-win.sh's adb_diag, and init
# had reaped that script at uptime 14.775. This function then spent its whole 120 s deadline
# waiting for a sample that could not exist, and never ran `adb devices` or `adb shell getprop` at
# all - so the artifact said "no complete getprop snapshot" about a transport nobody had asked.
# After ADB_PROPS_GRACE seconds without a sample, try adb anyway and say in the log that the
# sample was absent. What counts as a complete snapshot is unchanged: getprop must carry both
# ro.system.build.fingerprint and ro.build.version.release, or the read is refused.
read_image_adb_props() { # outdir
  local out=$1 devices serial state rc guest offset deadline started winner started_at sample_seen=no
  local diag="$out/adb-image-transport.log" props="$out/device-props.txt"
  : > "$diag"
  : > "$props"
  offset=$(stat -c %s "$out/serial.log" 2>/dev/null || echo 0)
  started_at=$SECONDS
  deadline=$((SECONDS + ${ADB_PROPS_DEADLINE:-120}))
  while [ "$SECONDS" -lt "$deadline" ]; do
    guest=$(tail -c +$((offset + 1)) "$out/serial.log" 2>/dev/null | tr -d '\r' | grep -a '^HARNESS-ADB phase=monitor ' | tail -1 || true)
    case "$guest" in
      *' adb_enabled=1 '*' usb_state=adb adbd=running '*) sample_seen=yes ;;
      *)
         if [ "$sample_seen" = no ] && [ $((SECONDS - started_at)) -lt "${ADB_PROPS_GRACE:-20}" ]; then
           printf '%s waiting for guest ADB readiness: %s\n' "$(date -u +%FT%TZ)" "${guest:-no fresh guest sample}" >> "$diag"
           sleep 4; continue
         fi
         printf '%s no fresh guest ADB readiness sample (%s); trying adb anyway\n' "$(date -u +%FT%TZ)" "${guest:-none}" >> "$diag"
         ;;
    esac
    printf '%s guest ready: %s\n' "$(date -u +%FT%TZ)" "${guest:-no sample}" >> "$diag"
    devices=$(timeout 5 adb devices -l 2>> "$diag") || devices=
    printf '%s\n' "$devices" >> "$diag"
    winner=
    for serial in emulator-5554 127.0.0.1:5555; do
      started=$(date -u +%FT%TZ)
      state=$(awk -v serial="$serial" '$1==serial {print $2; exit}' <<< "$devices")
      printf '%s serial=%s enumerated=%s\n' "$started" "$serial" "${state:-absent}" >> "$diag"
      if [ "$serial" = 127.0.0.1:5555 ] && [ -z "$state" ]; then
        printf 'adb connect %s\n' "$serial" >> "$diag"
        timeout 5 adb connect "$serial" >> "$diag" 2>&1 || true
      elif [ "$state" = offline ]; then
        printf 'adb -s %s reconnect (offline)\n' "$serial" >> "$diag"
        timeout 5 adb -s "$serial" reconnect >> "$diag" 2>&1 || true
      fi
      printf 'adb -s %s shell getprop\n' "$serial" >> "$diag"
      if timeout 12 adb -s "$serial" shell getprop > "$props.tmp" 2>> "$diag"; then
        if grep -Eq '^\[ro\.system\.build\.fingerprint\]: \[.+\]' "$props.tmp" &&
           grep -Eq '^\[ro\.build\.version\.release\]: \[.+\]' "$props.tmp"; then
          printf 'serial=%s getprop: fingerprint and release present\n' "$serial" >> "$diag"
          if [ -z "$winner" ]; then
            winner=$serial
            tr -d '\r' < "$props.tmp" > "$props"
          fi
        else
          printf 'serial=%s getprop: fingerprint or release missing\n' "$serial" >> "$diag"
        fi
      else
        rc=$?
        printf 'serial=%s getprop: rc=%s\n' "$serial" "$rc" >> "$diag"
      fi
    done
    if [ -n "$winner" ]; then
      ADB_SERIAL=$winner
      printf 'selected serial=%s\n' "$winner" >> "$diag"
      rm -f "$props.tmp"
      return 0
    fi
    sleep 4
  done
  printf 'No usable fingerprint before the guest readiness/read deadline\n' >> "$diag"
  rm -f "$props.tmp"
  return 1
}

FB_PORT="127.0.0.1:5554"

aavmf_code() {
  for f in /usr/share/AAVMF/AAVMF_CODE.fd /usr/share/qemu-efi-aarch64/QEMU_EFI.fd; do
    [ -f "$f" ] && { echo "$f"; return 0; }
  done
  die "no AAVMF/edk2 arm64 firmware found (apt install qemu-efi-aarch64)"
}

qemu_start() { # outdir
  local out=$1 code
  code=$(aavmf_code)
  # §15.1 source 5: QEMU's own -D trace.  It is QEMU's file, not the forwarder's: the
  # forwarder tails it into logs/<run>/qemu.log and is the only writer of that path
  # (Moos, 2026-12-22).  The log agent's forwarder tails exactly this path.
  mkdir -p "$out/captures"
  rm -f "$out/monitor.sock" "$out/qemu.pid" "$out/serial.log" "$out/hvc1.sock" \
        "$out/hvc-console.log" "$out/console-in.fifo" "$out/console-tap.state" "$out/console-tap.log"
  local machine="${QEMU_MACHINE:-virt}"
  local cpu="${QEMU_CPU:-max,pauth-impdef=on}"
  # 4096 was a default nobody had revisited. Measured on the actual runner (artifact host-env.txt,
  # run 50714475017): nproc 4, MemTotal 16324036 kB = 15.57 GiB. So the guest was given 4 of 4
  # vCPU and 4 of 15.57 GiB, and ~11.6 GiB sat idle for the whole boot.
  # The guest can have the memory, but not the whole machine: QEMU needs the guest's RAM plus the
  # 1 GiB translation buffer (tb-size=1024) plus ~0.3 GiB of device and QMP overhead, and the host
  # still has to run the flash (grow-super, e2fsck, debugfs), python and the artifact upload.
  # 12288 MB = 12 GiB guest + ~1.3 GiB QEMU = ~13.3 GiB, leaving ~2.2 GiB of 15.57 GiB for the host.
  # The default scales down on a smaller runner so a 7 GiB box cannot be OOM-killed by a number
  # chosen for a 16 GiB one, and QEMU_MEM still overrides everything.
  local host_mem_kb smp mem
  host_mem_kb=$(awk '/^MemTotal:/{print $2}' /proc/meminfo 2>/dev/null || echo 0)
  smp="${QEMU_SMP:-4}"
  if [ "${smp:-0}" -gt "$(nproc 2>/dev/null || echo 1)" ] 2>/dev/null; then
    smp=$(nproc 2>/dev/null || echo 1)
  fi
  if [ -n "${QEMU_MEM:-}" ]; then
    mem="$QEMU_MEM"
  elif [ "${host_mem_kb:-0}" -ge 15000000 ] 2>/dev/null; then
    mem=12288
  elif [ "${host_mem_kb:-0}" -ge 7000000 ] 2>/dev/null; then
    mem=6144
  else
    mem=4096
  fi
  log "qemu: machine=$machine cpu=$cpu mem=$mem smp=$smp host_mem_kb=${host_mem_kb:-0} host_nproc=$(nproc 2>/dev/null || echo 0)"
  printf 'mem_mb=%s smp=%s host_mem_kb=%s host_nproc=%s source=%s\n' \
    "$mem" "$smp" "${host_mem_kb:-0}" "$(nproc 2>/dev/null || echo 0)" \
    "$([ -n "${QEMU_MEM:-}" ] && echo QEMU_MEM || echo default)" > "$out/qemu-resources.txt" 2>/dev/null || true
  # Keep QMP on a private Unix socket; never tunnel it or bind it on TCP.
  local qmp_args=() pointer_args=(-device usb-tablet,bus=usb-bus.0) qmp_dir="$out/qmp-private"
  if [ "${QMP_INPUT:-off}" != off ]; then
    install -d -m 0700 "$qmp_dir" || return 1
    rm -f "$qmp_dir/control.sock"
    qmp_args=(-qmp "unix:$qmp_dir/control.sock,server=on,wait=off")
    if [ "$QMP_INPUT" = virtio-tablet ]; then
      pointer_args=(-device virtio-tablet-pci,id=qmp-virtio-tablet)
    fi
  fi
  # Two ways in. The image ships an ESP with GRUB, so UEFI is the documented route; if
  # KERNEL_PATH and INITRD_PATH are set we load the same kernel and ramdisk straight from
  # that ESP with GRUB's own command line, which takes the firmware and the boot menu out
  # of the path.
  local bootargs=()
  if [ -n "${KERNEL_PATH:-}" ] && [ -n "${INITRD_PATH:-}" ]; then
    bootargs=(-kernel "$KERNEL_PATH" -initrd "$INITRD_PATH" -append "${KERNEL_CMDLINE:-console=ttyAMA0}")
    log "boot: direct kernel $KERNEL_PATH + $INITRD_PATH"
  else
    # Fresh variable store from the same firmware package. The VM zip ships UTM's own
    # efi_vars.fd (a qcow2 64 MiB varstore from UTM's edk2 build); with a distro AAVMF
    # firmware that combination hangs right after the banner, before it loads anything,
    # which is exactly what the first boots did. An empty varstore makes the firmware do
    # its default removable-media boot and run the ESP's BOOTAA64.EFI.
    local vars="$out/AAVMF_VARS.fd"
    if [ ! -f "$vars" ]; then
      cp "${AAVMF_VARS:-/usr/share/AAVMF/AAVMF_VARS.fd}" "$vars"
    fi
    bootargs=(-drive if=pflash,unit=0,format=raw,readonly=on,file="$code" -drive if=pflash,unit=1,format=raw,file="$vars")
    log "boot: UEFI firmware $code with a fresh variable store"
  fi
  # A patched raw copy of the VM disk wins: patch_vm_cmdline leaves one behind, and booting
  # it avoids both the qcow2 lock and the qcow2 write amplification on a slow host.
  local vda_file="$out/vda.qcow2"
  if [ -f "$out/vda.raw" ]; then
    vda_file="$out/vda.raw"
  fi
  log "boot disk: $vda_file"
  # A host share the guest can write to: the picture the guest takes of itself should not have to
  # survive a 115200-baud console as base64, which drops lines. Mounted at /mnt/host in the guest.
  mkdir -p "$out/hostshare"
  local hvc_log="$out/hvc-console.log"
  if [ "${GUEST_LOGCAT_LOKI:-off}" = on ]; then
    install -d -m 0700 "$out/guest-logcat-private" || return 1
    hvc_log="$out/guest-logcat-private/hvc-console.log"
  fi
  # The host stream: what QEMU itself says, in the run's own artifact and feed. -daemonize used
  # to throw this away, because it closes stdio, so a QEMU warning or a refused device was
  # visible nowhere. The exact argv, the QEMU version and the host are written before the boot
  # so a run can be reproduced from its own files.
  local qemu=(qemu-system-aarch64
    -machine "$machine" -cpu "$cpu" -accel tcg,tb-size=1024,thread=multi \
    -D "$out/captures/qemu.raw.log" -d guest_errors,cpu_reset \
    -m "$mem" -smp "$smp" \
    "${bootargs[@]}" \
    -device virtio-blk-pci,drive=vda,bootindex=0,romfile= \
    -device virtio-blk-pci,drive=vdb,bootindex=1,romfile= \
    -drive if=none,id=vda,file="$vda_file",discard=unmap,detect-zeroes=unmap \
    -drive if=none,id=vdb,file="$out/vdb.qcow2",discard=unmap,detect-zeroes=unmap \
    -device virtio-net-pci,netdev=net0,romfile= \
    -netdev user,id=net0,hostfwd=tcp:127.0.0.1:5555-:5555,hostfwd=tcp:127.0.0.1:5554-:5554 \
    -device virtio-gpu-pci,romfile= -device ramfb -vnc 127.0.0.1:1 \
    -device qemu-xhci,id=usb-bus "${pointer_args[@]}" -device usb-kbd,bus=usb-bus.0 \
    -device virtio-rng-pci,romfile= -device virtio-serial \
    -virtfs local,path="$out/hostshare",mount_tag=hostshare,security_model=none,multidevs=remap \
    -audiodev none,id=audio0 -device intel-hda -device hda-output,audiodev=audio0 \
    -serial file:"$out/serial.log" \
    -chardev file,id=guestconsole,path="$out/guest-console.log" \
    -device virtconsole,chardev=guestconsole \
    -chardev socket,id=harnessconsole,path="$out/hvc1.sock",server=on,wait=off,logfile="$hvc_log" \
    -device virtconsole,chardev=harnessconsole \
    "${qmp_args[@]}" \
    -monitor unix:"$out/monitor.sock",server,nowait \
    -pidfile "$out/qemu.pid")
  printf '%s\n' "${qemu[@]}" > "$out/qemu-cmdline.txt"
  { printf 'joined:'; printf ' %q' "${qemu[@]}"; printf '\n'; } >> "$out/qemu-cmdline.txt"
  qemu-system-aarch64 --version > "$out/qemu-version.txt" 2>&1 || true
  {
    echo "host: $(uname -srmo 2>/dev/null || uname -a)"
    echo "nproc: $(nproc 2>/dev/null || echo unknown)"
    echo "memory: $(awk '/^MemTotal:/{print $2" kB"}' /proc/meminfo 2>/dev/null)"
    echo "python: $(python3 --version 2>&1)"
    echo "qemu: $(head -1 "$out/qemu-version.txt" 2>/dev/null)"
    echo "kernel file: $(file -b "${KERNEL_PATH:-none}" 2>/dev/null || echo 'booted through UEFI/GRUB from the ESP')"
    echo "run: ${GITHUB_RUN_ID:-local} variant=$(basename "$out")"
  } > "$out/host-env.txt"
  { echo "# host stream, run ${GITHUB_RUN_ID:-local}, variant $(basename "$out")"
    echo "# $(head -1 "$out/qemu-version.txt" 2>/dev/null)"
    echo "# $(sed -n 's/^host: //p' "$out/host-env.txt")"
    sed 's/^/# argv: /' "$out/qemu-cmdline.txt"; } > "$out/qemu-host.log"
  nohup "${qemu[@]}" > "$out/qemu-stdout.log" 2>> "$out/qemu-host.log" &
  echo $! > "$out/qemu.pid"
  sleep 1
  # Without -daemonize a refused device or a bad option shows up as a dead process and a line
  # in qemu-host.log, instead of a silent pass that waits 15 minutes for a console that will
  # never print. Fail here, with QEMU's own words.
  if ! kill -0 "$(cat "$out/qemu.pid")" 2>/dev/null; then
    milestone "$out" qemu-exited-early "$(tail -3 "$out/qemu-host.log" 2>/dev/null | tr '\n' ' ' | cut -c1-300)"
    die "qemu exited immediately: $(tail -3 "$out/qemu-host.log" 2>/dev/null | tr '\n' ' ' | cut -c1-300)"
  fi
  log "qemu started, pid $(cat "$out/qemu.pid" 2>/dev/null || echo '?')"
  if [ "${QMP_INPUT:-off}" != off ]; then
    [ -S "$qmp_dir/control.sock" ] || die "QMP socket not created: $qmp_dir/control.sock"
    milestone "$out" qmp-local-socket "$qmp_dir/control.sock (runner-local Unix socket)"
  fi
  # The second virtio console is where the guest's root shell listens (harness-vendor/
  # optional root shell, off by default). QEMU only writes a socket chardev's logfile while a client is
  # attached, so keep one attached for the whole pass and pump typed lines into it.
  nohup python3 "$(dirname "${BASH_SOURCE[0]}")/console-tap.py" "$out" >> "$out/console-tap.log" 2>&1 &
  echo $! > "$out/console-tap.pid"
  log "console tap started, pid $(cat "$out/console-tap.pid" 2>/dev/null || echo '?')"
}

console_send() { # outdir line
  local out=$1 line=$2
  [ -p "$out/console-in.fifo" ] || { log "warning: no console fifo yet"; return 1; }
  printf '%s\r' "$line" > "$out/console-in.fifo" 2>/dev/null || { log "warning: could not type into the console"; return 1; }
}

# Type into the guest's root shell on hvc1. This is the interactive channel; the evidence
# dump that matters is written by the guest itself to ttyAMA0 (harness-win.sh), so a
# silent or dead shell here does not cost the pass its evidence.
console_probe() { # outdir
  local out=$1 delay=${CONSOLE_PROBE_DELAY:-120}
  sleep "$delay"
  milestone "$out" console-probe "typing into the hvc1 root shell after ${delay}s"
  console_send "$out" 'echo HARNESS-CONSOLE-ALIVE' || return 0
  sleep 10
  console_send "$out" 'id'
  sleep 6
  console_send "$out" 'getprop ro.system.build.fingerprint'
  sleep 6
  console_send "$out" 'logcat -d -b all -v threadtime | grep -icE "odsign"'
  sleep 6
  # The guest's own words for the processes that matter, read through the console shell because
  # adb never comes up in a broken boot. zygote exits with status 1 and says nothing on the
  # kernel console; logcat is where it explains itself.
  console_send "$out" 'logcat -d -b all -v threadtime | grep -iE "zygote|system_server|libandroidicu|libicu" | tail -25'
  sleep 10
  console_send "$out" 'echo HARNESS-LOGCAT-DONE'
  milestone "$out" console-probe-done
}

qemu_monitor() { # outdir command...
  local out=$1; shift
  python3 - "$out/monitor.sock" "$*" <<'PY'
import socket, sys, time
sock, cmd = sys.argv[1], sys.argv[2]
s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
s.settimeout(20)
s.connect(sock)
time.sleep(0.2)
try: s.recv(65536)
except Exception: pass
s.sendall((cmd + "\n").encode())
time.sleep(0.4)
try: s.recv(65536)
except Exception: pass
s.close()
PY
}

qemu_screendump() { # outdir path.ppm
  qemu_monitor "$1" "screendump $2"
  [ -s "$2" ] || log "warning: screendump produced nothing"
}

qemu_sendkey() { # outdir keys...
  local out=$1; shift
  local k
  for k in "$@"; do qemu_monitor "$out" "sendkey $k"; sleep 1; done
}

probe_diagnostics() { # outdir seconds
  local out=$1 secs=${2:-600} start now
  mkdir -p "$out/screens"
  start=$(date +%s)
  while :; do
    now=$(date +%s)
    [ $((now - start)) -lt "$secs" ] || break
    {
      echo "--- t=$((now - start))s $(date -u +%H:%M:%SZ)"
      echo "qemu alive: $(kill -0 "$(cat "$out/qemu.pid" 2>/dev/null)" 2>/dev/null && echo yes || echo no)"
      echo "host listener on 5555: $(ss -ltn 2>/dev/null | grep -c ':5555')"
      echo "host connections on 5555: $(ss -tn 2>/dev/null | grep -c ':5555')"
      echo "adb devices:"; adb devices -l 2>&1 | tail -n +2
      echo "sys.boot_completed: $(adb -s "$ADB_SERIAL" shell getprop sys.boot_completed 2>&1 | tr -d '\r')"
      echo "init.svc.bootanim: $(adb -s "$ADB_SERIAL" shell getprop init.svc.bootanim 2>&1 | tr -d '\r')"
    } >> "$out/probe.txt" 2>&1
    qemu_screendump "$out" "$out/screens/probe-$((now - start))s.ppm" || true
    if [ $((now - start)) -eq 90 ] || [ $((now - start)) -eq 240 ]; then
      log "probe: sending Enter in case a boot menu is waiting"
      qemu_sendkey "$out" ret
    fi
    sleep 30
  done
}

qemu_stop() { # outdir
  local out=$1 pid
  if [ -f "$out/qemu.pid" ]; then
    pid=$(cat "$out/qemu.pid")
    qemu_monitor "$out" "quit" || true
    sleep 3
    kill "$pid" 2>/dev/null || true
    sleep 2
    kill -9 "$pid" 2>/dev/null || true
  fi
  adb disconnect "$ADB_SERIAL" >/dev/null 2>&1 || true
}

adb_() { adb -s "$ADB_SERIAL" "$@"; }

wait_for_boot() { # outdir timeout_seconds [label]
  local out=$1 timeout=$2 label=${3:-boot} start now bc src offset
  start=$(date +%s)
  # The guest's own init writes `processing action (sys.boot_completed=1)` to the serial
  # console as it fires the boot-completed actions, and that is the guest's word, not a
  # convenience. adb is the convenience: on this ROM adbd can come up as shell and never take
  # an adb connection at all while the guest is fully booted, which turned two booted VMs into
  # 600s timeouts today (runs 50501376480 and moos-labs 50501553403). Gate on either, and say
  # which one fired. Only serial output written after this call counts: on the image pass the
  # log already holds the base VM's boot, and that must not satisfy the image's own gate.
  offset=$(stat -c %s "$out/serial.log" 2>/dev/null || echo 0)
  milestone "$out" "${label}-wait-started" "budget ${timeout}s"
  while :; do
    now=$(date +%s)
    [ $((now - start)) -lt "$timeout" ] || { log "boot timeout after ${timeout}s"; milestone "$out" "${label}-timeout" "budget ${timeout}s expired"; return 1; }
    adb_pick_serial >/dev/null
    # Keep this run's console branch current from inside the pass itself.
    live_publish "$out" || true
    bc=$(adb_ shell getprop sys.boot_completed 2>/dev/null | tr -d '\r\n ')
    src=adb
    if [ "$bc" != "1" ]; then
      # Match init's own action line, not any text that happens to contain the property name:
      # our evidence dump writes logcat to the console, and keystore2 logs "monitoring for
      # sys.boot_completed=1", which satisfied this gate in runs 50534650322 and 50534903413
      # at guest t=131 while zygote had not started at all.
      # grep -c, not grep -q: under `set -o pipefail` a -q that exits at the match gives tail
      # SIGPIPE, the pipeline returns 141, and the gate silently never fires. Run 50689911399
      # booted at guest t=705 with 14 boot_completed lines in the log and still timed out at
      # 900s for exactly this reason; it only ever worked when the match sat at the tail.
      bc_lines=$(tail -c +$((offset + 1)) "$out/serial.log" 2>/dev/null | grep -acE 'processing action \(sys\.boot_completed=1\)' || true)
      if [ "${bc_lines:-0}" -gt 0 ]; then
        bc=1; src=serial
      fi
    fi
    # When BOOT_NONCE is set, the image's boot only counts if the guest printed that nonce
    # first: the serial log spans more than one boot, and a stale boot_completed line has
    # already been credited to the wrong one.
    if [ "$bc" = "1" ] && [ -n "${BOOT_NONCE:-}" ]; then
      local nline bline
      nline=$(grep -an -- "HARNESS-BOOT-IDENT nonce=${BOOT_NONCE}" "$out/serial.log" 2>/dev/null | tail -1 | cut -d: -f1)
      bline=$(grep -an 'processing action (sys\.boot_completed=1)' "$out/serial.log" 2>/dev/null | tail -1 | cut -d: -f1)
      if [ -z "$nline" ] || [ -z "$bline" ] || [ "${bline:-0}" -le "${nline:-0}" ]; then
        bc=0
        if [ -z "$nline" ] && [ $(((now - start) % 120)) -lt 20 ]; then
          milestone "$out" "${label}-nonce-missing" "no HARNESS-BOOT-IDENT nonce=${BOOT_NONCE} yet: the instrumentation has not run in this boot"
        fi
      fi
    fi
    if [ "$bc" = "1" ]; then
      log "boot_completed after $((now - start))s (evidence: $src${BOOT_NONCE:+, nonce ${BOOT_NONCE} seen first})"
      milestone "$out" "${label}-boot_completed" "after $((now - start))s, evidence=$src"
      return 0
    fi
    if [ $(((now - start) % 300)) -lt 25 ]; then
      mkdir -p "$out/screens"
      qemu_screendump "$out" "$out/screens/boot-$((now - start))s.ppm" || true
    fi
    sleep "${BOOT_POLL_SECONDS:-20}"
  done
}

wait_for_adb() { # outdir timeout_seconds [label]
  local out=$1 timeout=$2 label=${3:-adb} start now state
  start=$(date +%s)
  # boot_completed is the guest's word; an adb *device* (not "offline", not "unauthorized")
  # is a different fact and arrives later. Run 50506589377 passed the boot gate on serial
  # evidence and then died six seconds later on `adb: device offline`, so wait for the
  # transport to actually carry a device before the pass touches it.
  while :; do
    adb_pick_serial >/dev/null
    state=$(adb devices 2>/dev/null | awk 'NR>1 && $2=="device"{print "device"; exit}')
    if [ "$state" = device ]; then
      milestone "$out" "${label}-online" "after $(( $(date +%s) - start ))s"
      return 0
    fi
    now=$(date +%s)
    [ $((now - start)) -lt "$timeout" ] || { milestone "$out" "${label}-unavailable" "no adb device after ${timeout}s"; return 1; }
    sleep "${BOOT_POLL_SECONDS:-20}"
  done
}

FB_SERIAL=""

fb_detect() {
  local s
  for s in "tcp:$FB_PORT" "$FB_PORT"; do
    if timeout 20 fastboot -s "$s" getvar product 2>&1 | grep -q 'product:'; then
      FB_SERIAL=$s
      return 0
    fi
  done
  return 1
}

fb() {
  # Every fastboot call is bounded. A fastboot command against an endpoint that answers the
  # protocol but never replies to a getvar hung four lanes for half an hour each, and a hung
  # command is indistinguishable from a slow test until the ceiling fires.
  timeout "${FB_TIMEOUT:-60}" fastboot -s "${FB_SERIAL:-tcp:$FB_PORT}" "$@" 2>&1
}

wait_for_fastboot() { # timeout_seconds
  local timeout=$1 start now
  start=$(date +%s)
  while :; do
    now=$(date +%s)
    [ $((now - start)) -lt "$timeout" ] || return 1
    # Publish while we wait. Nothing else in the pass runs a loop before the image boot now
    # that the base VM is gone, and without this the console branch stays empty for the whole
    # disk-prep and fastbootd phase, which reads exactly like a dead guest.
    live_publish "$OUT" 2>/dev/null || true
    if fb_detect; then
      log "fastbootd reachable after $((now - start))s (serial form $FB_SERIAL)"
      return 0
    fi
    if adb -s "$ADB_SERIAL" shell getprop sys.boot_completed 2>/dev/null | tr -d '\r\n ' | grep -q '^1$'; then
      log "device came back to a normal boot instead of fastbootd"
      return 1
    fi
    sleep 10
  done
}
