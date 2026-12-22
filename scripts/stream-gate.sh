#!/usr/bin/env bash
# A run may not continue without complete live logs from the host and the guest. That is a hard
# gate, not a warning (Sherbo, Telegram 201500824, 04:01), and it exists because run 50707537548
# looked healthy while its guest logcat stream had been dead for 23 minutes: the crash that
# mattered had no record, and every "not observed" reading taken from it was worthless.
#
# Host stream: the QEMU console (serial.log, ttyAMA0), the guest console (hvc-console.log, hvc1,
# written by QEMU's own chardev logfile) and QEMU's stderr (qemu-host.log), all unfiltered, for
# the whole attempt. Live means the process is alive and the console is still growing.
#
# Guest stream: the guest's own logcat writer announces itself in hvc-console.log with
#   HARNESS-LIVE-LOGCAT ---- stream start uptime=N boot_completed=X mode=Y ----
# and announces every exit with
#   HARNESS-LIVE-LOGCAT ---- stream ended uptime=N, restarting ----
# A planned switch from the filtered tail to the full stream is not an exit and prints
#   HARNESS-LIVE-LOGCAT ---- stream switch uptime=N mode=full ----
# followed by the next start marker. That line is deliberately not part of this contract: only
# "stream ended" means the record broke, and the writer must never use the end wording for a
# switch. Both patterns below are exact substrings, so "stream switch" cannot satisfy the end
# pattern and the switch line cannot be read as a start either.
# Live means a start marker exists with no end marker after it. Once the gate passes, any end
# marker is a hard stop for the whole attempt: the watcher records it and terminates the pass.
#
# usage: stream-gate.sh host  <outdir> [wait_s]   exit 0 live, 1 dead (reason on stdout)
#        stream-gate.sh guest <outdir> [wait_s]   same
#        stream-gate.sh state <outdir>            the recorded state line
#        stream-gate.sh watch <outdir> <pass_pid> record and hard-stop when the guest stream ends
set -uo pipefail

MODE=${1:?mode}
OUT=${2:?outdir}
WAIT=${3:-0}
STATE="$OUT/stream-gate.state"
LOG="$OUT/stream-gate.log"
SERIAL="$OUT/serial.log"
# The guest console log is not always at the run root. scripts/vm.sh:187-190 moves QEMU's
# `-serial file:` into guest-logcat-private/ when GUEST_LOGCAT_LOKI=on, so that the Loki push reads
# a mode-0700 directory, and two other readers already follow the switch: loki-logcat.py:25 and
# qmp-proof.py:38. This gate did not, so on lane 51115001320 the flag moved the log and the gate
# looked at the old path and reported `hvc-console.log missing (QEMU is not logging the guest
# console)` - the pass stopped before its flash with the console 306,905 bytes long on the other
# serial line. One path rule, read the same way everywhere it is read.
HVC="$OUT/hvc-console.log"
if [ "${GUEST_LOGCAT_LOKI:-off}" = on ]; then
  HVC="$OUT/guest-logcat-private/hvc-console.log"
fi
QHOST="$OUT/qemu-host.log"

stamp() { date -u '+%Y-%m-%dT%H:%M:%SZ'; }

host_reason() {
  qp=$(cat "$OUT/qemu.pid" 2>/dev/null || true)
  [ -n "$qp" ] && kill -0 "$qp" 2>/dev/null || { echo "qemu process not alive (pid=${qp:-none})"; return 1; }
  [ -s "$QHOST" ] || { echo "qemu-host.log missing or empty"; return 1; }
  [ -f "$SERIAL" ] || { echo "serial.log missing"; return 1; }
  [ -f "$HVC" ] || { echo "hvc-console.log missing (QEMU is not logging the guest console)"; return 1; }
  a=$(stat -c %s "$SERIAL")
  # A guest that reboots prints nothing for a while, and that is not a dead stream: run 50712695219
  # was refused before its flash because the console paused for five seconds while the base VM shut
  # down into fastbootd. So growth is looked for over 30 seconds, and growth since the previous
  # gate check counts too - the console having produced bytes since we last looked is the proof
  # that the stream is live, whether or not it is talking this instant.
  for _ in 1 2 3 4 5 6; do
    sleep 5
    b=$(stat -c %s "$SERIAL")
    [ "$b" -gt "$a" ] && break
  done
  prev=$(cat "$OUT/stream-gate.serial-bytes" 2>/dev/null || echo 0)
  if [ "${b:-0}" -le "${a:-0}" ]; then
    if [ "${b:-0}" -gt "${prev:-0}" ]; then
      printf '%s\n' "$b" > "$OUT/stream-gate.serial-bytes" 2>/dev/null || true
      echo "ok serial.log=${b}B grew since the previous gate check (prev=${prev}B), quiet in the last 30s qemu-host.log=$(stat -c %s "$QHOST")B hvc-console.log=$(stat -c %s "$HVC")B qemu_pid=$qp"
      return 0
    fi
    echo "serial.log has not grown in 30s and not since the previous gate check (prev=${prev}B now=${b}B)"; return 1
  fi
  printf '%s\n' "$b" > "$OUT/stream-gate.serial-bytes" 2>/dev/null || true
  echo "ok serial.log=${b}B(+$((b - a))) qemu-host.log=$(stat -c %s "$QHOST")B hvc-console.log=$(stat -c %s "$HVC")B qemu_pid=$qp"
}

guest_counts() {
  [ -f "$HVC" ] || { echo "0 0 0"; return; }
  s=$(grep -ac -- 'HARNESS-LIVE-LOGCAT ---- stream start' "$HVC" 2>/dev/null || true)
  e=$(grep -ac -- 'HARNESS-LIVE-LOGCAT ---- stream ended' "$HVC" 2>/dev/null || true)
  # Line number of the last start and the last end decide whether a stream is open right now.
  ls=$(grep -an -- 'HARNESS-LIVE-LOGCAT ---- stream start' "$HVC" 2>/dev/null | tail -1 | cut -d: -f1 || true)
  le=$(grep -an -- 'HARNESS-LIVE-LOGCAT ---- stream ended' "$HVC" 2>/dev/null | tail -1 | cut -d: -f1 || true)
  echo "${s:-0} ${e:-0} ${ls:-0}:${le:-0}"
}

guest_reason() {
  read -r s e pos <<<"$(guest_counts)"
  ls=${pos%%:*}; le=${pos##*:}
  if [ "${s:-0}" -lt 1 ]; then echo "no guest stream start marker in hvc-console.log yet (starts=0)"; return 1; fi
  if [ "${le:-0}" -gt "${ls:-0}" ]; then echo "guest stream ended after its last start (starts=$s ends=$e)"; return 1; fi
  echo "ok starts=$s ends=$e last_start_line=$ls"
}

write_state() { # host guest restarts detail
  printf 'stream-gate host=%s guest=%s restarts=%s checked_at=%s %s\n' \
    "$1" "$2" "$3" "$(stamp)" "${4:-}" > "$STATE"
}

case "$MODE" in
  host)
    deadline=$(( $(date +%s) + WAIT ))
    while :; do
      if r=$(host_reason); then
        printf 'HARNESS-STREAM-GATE host=live %s\n' "$r"
        printf '%s HARNESS-STREAM-GATE host=live %s\n' "$(stamp)" "$r" >> "$LOG"
        write_state live "$(sed -n 's/.*guest=\([a-z]*\).*/\1/p' "$STATE" 2>/dev/null || echo unknown)" 0 "host:$r"
        exit 0
      fi
      [ "$(date +%s)" -ge "$deadline" ] && { printf 'HARNESS-STREAM-GATE host=dead reason="%s"\n' "$r"; printf '%s HARNESS-STREAM-GATE host=dead reason="%s"\n' "$(stamp)" "$r" >> "$LOG"; write_state dead unknown 0 "host:$r"; exit 1; }
      sleep 5
    done
    ;;
  guest)
    deadline=$(( $(date +%s) + WAIT ))
    while :; do
      if r=$(guest_reason); then
        read -r s e _ <<<"$(guest_counts)"
        printf 'HARNESS-STREAM-GATE guest=live %s\n' "$r"
        printf '%s HARNESS-STREAM-GATE guest=live %s\n' "$(stamp)" "$r" >> "$LOG"
        write_state "$(sed -n 's/.*host=\([a-z]*\).*/\1/p' "$STATE" 2>/dev/null || echo unknown)" live "$e" "guest:$r"
        exit 0
      fi
      [ "$(date +%s)" -ge "$deadline" ] && { printf 'HARNESS-STREAM-GATE guest=dead reason="%s"\n' "$r"; printf '%s HARNESS-STREAM-GATE guest=dead reason="%s"\n' "$(stamp)" "$r" >> "$LOG"; write_state "$(sed -n 's/.*host=\([a-z]*\).*/\1/p' "$STATE" 2>/dev/null || echo unknown)" dead 0 "guest:$r"; exit 1; }
      sleep 5
    done
    ;;
  state)
    cat "$STATE" 2>/dev/null || echo "stream-gate host=unknown guest=unknown restarts=unknown not_checked"
    ;;
  watch)
    PASS_PID=${3:?pass pid}
    read -r base_s base_e _ <<<"$(guest_counts)"
    printf '%s watcher armed, baseline starts=%s ends=%s\n' "$(stamp)" "$base_s" "$base_e" >> "$LOG"
    while :; do
      sleep 10
      kill -0 "$PASS_PID" 2>/dev/null || { printf '%s pass %s gone, watcher stops\n' "$(stamp)" "$PASS_PID" >> "$LOG"; exit 0; }
      # B15: "push failure 3x = halt". The Loki shipper records a halt marker when three
      # consecutive pushes fail; the attempt stops here rather than running on with a hole in
      # its log. Silence is not health, the same rule as the guest stream ending.
      # C4: two failed feed pushes in a row halt the pass. Its marker is separate from the Loki
      # one (B15), so each names its own subject and a pass carrying both records both.
      if [ -f "$OUT/live-state/push-halt" ]; then
        why=$(tr '\n' ' ' < "$OUT/live-state/push-halt")
        line="HARNESS-STREAM-HARDSTOP feed push halted at $(stamp): $why"
        printf '%s %s\n' "$(stamp)" "$line" >> "$LOG"
        printf '%s\n' "$line" >&2
        write_state "$(sed -n 's/.*host=\([a-z]*\).*/\1/p' "$STATE" 2>/dev/null || echo unknown)" dead \
          "$(sed -n 's/.*restarts=\([0-9]*\).*/\1/p' "$STATE" 2>/dev/null || echo 0)" "hardstop:feed push halted"
        kill -TERM "$PASS_PID" 2>/dev/null || true
        exit 1
      fi
      if [ -f "$OUT/live-state/loki-halt" ]; then
        why=$(tr '\n' ' ' < "$OUT/live-state/loki-halt")
        line="HARNESS-STREAM-HARDSTOP loki push halted at $(stamp): $why"
        printf '%s %s\n' "$(stamp)" "$line" >> "$LOG"
        printf '%s\n' "$line" >&2
        write_state "$(sed -n 's/.*host=\([a-z]*\).*/\1/p' "$STATE" 2>/dev/null || echo unknown)" dead \
          "$(sed -n 's/.*restarts=\([0-9]*\).*/\1/p' "$STATE" 2>/dev/null || echo 0)" "hardstop:loki push halted"
        kill -TERM "$PASS_PID" 2>/dev/null || true
        exit 1
      fi
      read -r s e pos <<<"$(guest_counts)"
      # Any end marker after the gate passed is a hard stop, even when the writer came straight
      # back: the attempt would be continuing over a gap in its own record. The restart loop
      # keeps running so the record continues, but this attempt does not.
      if [ "${e:-0}" -gt "${base_e:-0}" ]; then
        ls=${pos%%:*}; le=${pos##*:}
        line="HARNESS-STREAM-HARDSTOP guest stream ended at $(stamp) (starts=$s ends=$e, last_start_line=$ls, last_end_line=$le): the attempt is stopped because it has no complete guest log"
        printf '%s %s\n' "$(stamp)" "$line" >> "$LOG"
        printf '%s\n' "$line" >&2
        write_state "$(sed -n 's/.*host=\([a-z]*\).*/\1/p' "$STATE" 2>/dev/null || echo unknown)" dead "$e" "hardstop:guest stream ended"
        kill -TERM "$PASS_PID" 2>/dev/null || true
        exit 1
      fi
    done
    ;;
  *) echo "unknown mode $MODE" >&2; exit 2 ;;
esac
