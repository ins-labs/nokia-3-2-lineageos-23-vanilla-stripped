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
HVC="$OUT/hvc-console.log"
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
        write_state live "$(sed -n 's/.*guest=\([a-z]*\).*/\1/p' "$STATE" 2>/dev/null || echo unknown)" 0 "host:$r"
        exit 0
      fi
      [ "$(date +%s)" -ge "$deadline" ] && { printf 'HARNESS-STREAM-GATE host=dead reason="%s"\n' "$r"; write_state dead unknown 0 "host:$r"; exit 1; }
      sleep 5
    done
    ;;
  guest)
    deadline=$(( $(date +%s) + WAIT ))
    while :; do
      if r=$(guest_reason); then
        read -r s e _ <<<"$(guest_counts)"
        printf 'HARNESS-STREAM-GATE guest=live %s\n' "$r"
        write_state "$(sed -n 's/.*host=\([a-z]*\).*/\1/p' "$STATE" 2>/dev/null || echo unknown)" live "$e" "guest:$r"
        exit 0
      fi
      [ "$(date +%s)" -ge "$deadline" ] && { printf 'HARNESS-STREAM-GATE guest=dead reason="%s"\n' "$r"; write_state "$(sed -n 's/.*host=\([a-z]*\).*/\1/p' "$STATE" 2>/dev/null || echo unknown)" dead 0 "guest:$r"; exit 1; }
      sleep 5
    done
    ;;
  state)
    cat "$STATE" 2>/dev/null || echo "stream-gate host=unknown guest=unknown restarts=unknown not_checked"
    ;;
  watch)
    PASS_PID=${3:?pass pid}
    # A writer that announces an exit and comes straight back is a restart, not a dead stream:
    # lane 50722610823 lost a healthy attempt because `stream ended` at hvc-console.log line 1522
    # was followed by `stream start` at line 1523 and the watcher stopped on the end marker alone.
    # The guest's kernel serial is the thing that proves the guest itself is alive, and it does not
    # depend on any marker of ours, so it decides whether a closed stream is the guest's fault or
    # ours. A stream that closes and stays closed while the guest keeps logging still stops the
    # attempt: the grace window is for a restart, not for a gap in the record.
    grace=${GATE_RESUME_GRACE:-60}
    tick=${GATE_TICK:-10}
    read -r base_s base_e _ <<<"$(guest_counts)"
    printf '%s watcher armed, baseline starts=%s ends=%s grace=%ss tick=%ss\n' \
      "$(stamp)" "$base_s" "$base_e" "$grace" "$tick" >> "$LOG"
    closed_since=
    serial_at_close=0
    hardstop() { # reason
      local line
      line="HARNESS-STREAM-HARDSTOP guest stream ended at $(stamp) ($1): the attempt is stopped because it has no complete guest log"
      printf '%s %s\n' "$(stamp)" "$line" >> "$LOG"
      printf '%s\n' "$line" >&2
      write_state "$(sed -n 's/.*host=\([a-z]*\).*/\1/p' "$STATE" 2>/dev/null || echo unknown)" dead "$2" "hardstop:guest stream ended"
      kill -TERM "$PASS_PID" 2>/dev/null || true
      exit 1
    }
    while :; do
      sleep "$tick"
      kill -0 "$PASS_PID" 2>/dev/null || { printf '%s pass %s gone, watcher stops\n' "$(stamp)" "$PASS_PID" >> "$LOG"; exit 0; }
      read -r s e pos <<<"$(guest_counts)"
      ls=${pos%%:*}; le=${pos##*:}
      if [ "${le:-0}" -gt "${ls:-0}" ]; then
        now=$(date +%s)
        if [ -z "$closed_since" ]; then
          # The first sight of a closed stream decides nothing. A writer that is about to
          # restart and a guest that has stopped logging look identical at that instant, and so
          # do two samples of the same serial file taken a millisecond apart: run 50732050975 was
          # stopped at 05:29:55Z by exactly that mistake, with the guest alive and still logging
          # eleven seconds later. Only a state that persists past the grace window is evidence.
          closed_since=$now
          serial_at_close=$(stat -c %s "$SERIAL" 2>/dev/null || echo 0)
          printf '%s guest stream closed at line %s (start line %s), watching for %ss: serial=%sB\n' \
            "$(stamp)" "$le" "$ls" "$grace" "${serial_at_close:-0}" >> "$LOG"
        elif [ $(( now - closed_since )) -ge "$grace" ]; then
          serial_now=$(stat -c %s "$SERIAL" 2>/dev/null || echo 0)
          if [ "${serial_now:-0}" -gt "${serial_at_close:-0}" ]; then
            hardstop "starts=$s ends=$e last_start_line=$ls last_end_line=$le, no restart in ${grace}s while the guest kernel serial kept growing (${serial_at_close}B to ${serial_now}B)" "$e"
          else
            hardstop "starts=$s ends=$e last_start_line=$ls last_end_line=$le, no restart in ${grace}s and the guest kernel serial did not grow (${serial_at_close}B to ${serial_now}B)" "$e"
          fi
        fi
      else
        if [ -n "$closed_since" ]; then
          printf '%s guest stream resumed: start line %s follows end line %s, not stopping\n' "$(stamp)" "$ls" "$le" >> "$LOG"
        fi
        closed_since=
      fi
    done
    ;;
  *) echo "unknown mode $MODE" >&2; exit 2 ;;
esac
