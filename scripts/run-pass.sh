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
[ "$MODE" = full ] || die "the probe and stock lanes were built on the base Android's adb and went with it; use stage: full"
# One change per lane, named by the label, so an effect is attributable to one thing.
if [ -z "${PERF_PROFILE:-}" ] || [ "${PERF_PROFILE}" = off ]; then
  case "${VARIANT_LABEL:-}" in
    perf-timeout4) PERF_PROFILE=timeout4 ;;
    perf-display1024) PERF_PROFILE=display1024 ;;
    perf-dexopt-verify) PERF_PROFILE=dexopt-verify ;;
    perf-timeout4-display1024) PERF_PROFILE=timeout4-display1024 ;;
    *) PERF_PROFILE=off ;;
  esac
fi
export PERF_PROFILE
# Same idea for the QEMU shape: the label carries the one change, so the workflow inputs stay
# untouched and a lane cannot accidentally stack two settings.
case "${VARIANT_LABEL:-}" in
  perf-smp3) QEMU_SMP=3; export QEMU_SMP ;;
esac

OUT="$WORK/out-$VARIANT"
rm -rf "$OUT"; mkdir -p "$OUT"
printf 'host_utc\tmilestone\tphase\tguest_uptime_s\n' > "$OUT/phase-clocks.tsv"
# §15.1 source 7: a heartbeat every 10 s for the life of the pass, so the stream is never
# quiet for more than the 15 s B4 allows even between milestones.  The loop ends when this
# script does: $$ is this shell's pid, so the subshell sees it disappear.
if [ -n "${LOGAGENT_CAPTURES:-}" ] && [ -x "$LOGCAP" ]; then
  ( while kill -0 $$ 2>/dev/null; do
      "$LOGCAP" heartbeat "STATE phase=${PHASE:-pass} tick pid=$$" || true
      sleep 10
    done ) &
fi
# A9's phase record: `<guest uptime in seconds> <phase>` per line, appended as each boundary is
# crossed and never rewritten, read by checks/check_phase_doom.py. All four boundaries are written
# here: vm-start (guest uptime is zero by definition at kernel start), boot-completed (when the
# guest says it fired), settle-end (settle_phase, SETTLE_S seconds later on the guest clock) and
# pass-end (from the single exit path below, so a pass that dies during the settle still records
# where it ended). Firmware time before the kernel is not in the guest clock and is not added from
# the host clock; the check prints that exclusion on every run.
# A9's settle, tiered by Moos's rulings of 2026-12-22. The final one: "Keep mechanism, TCG budget
# back to 1800." So the tier is a declaration the run carries in its own artifact, and the budget is
# the plan's 1800 s either way. A lane that declares nothing is held to 1800 s as before, and an
# unknown tier name is a hard stop.
SETTLE_TIER="${SETTLE_TIER:-}"
case "$SETTLE_TIER" in
  "")   SETTLE_S="${SETTLE_S:-1800}" ;;
  tcg)  SETTLE_S="${SETTLE_S:-1800}" ;;
  *)    die "SETTLE_TIER=${SETTLE_TIER} is not a tier this pass knows; the tiers are: tcg, or empty for the plan's 1800 s" ;;
esac
# What A9 asks for, so the record can state the fraction this lane is taking.
SETTLE_OF_S="${SETTLE_OF_S:-1800}"
SETTLE_GUARD_S="${SETTLE_GUARD_S:-600}"  # how long past the budget to wait for a guest that is not moving
# The budget above is guest seconds; the wait below is bounded in host seconds. Run 50992072790
# measured the settle completing in 1990.909 host seconds for its 1800 guest seconds, about 1.11
# host seconds per guest second, with the guest advancing the whole way. The ~0.04x ratio this
# comment used to cite came from a logcat stream that lagged the console and then froze; it was not
# a property of the guest and nothing uses it.
# The cap takes the same factor as every other host budget (HOST_BUDGET_FACTOR, 4 by default) on
# Moos's ruling of 2026-12-22: scale all host budgets by the same factor, keep guest-second
# semantics. A lane may state its own value in its workflow; the cap, the factor and the guest
# clock source are printed at settle-started and again in the host-budgets milestone either way.
SETTLE_HOST_FACTOR="${SETTLE_HOST_FACTOR:-4}"
printf '# A9 phase boundaries: <guest uptime in seconds> <phase>, appended as each is crossed\n' > "$OUT/phases.txt"
# The tier the lane is taking, in the run's own artifact: checks/check_phase_doom.py reads this
# file and holds a lane that declares nothing to the plan's 1800 s. The fraction is stated, not
# inferred, because the shortfall is the thing a reader has to see.
if [ -n "$SETTLE_TIER" ]; then
  {
    printf 'tier=%s\n' "$SETTLE_TIER"
    printf 'settle_s=%s\n' "$SETTLE_S"
    printf 'fraction=%s/1800\n' "$SETTLE_S"
  } > "$OUT/settle-tier.txt"
  milestone "$OUT" settle-tier "tier=$SETTLE_TIER settle=${SETTLE_S}s fraction=${SETTLE_S}/1800"
fi
# The pass has to say why it stopped, not only that it did: a reader who sees rc=1 should not
# have to reconstruct the reason from the tail of a log. And the artifact owes two files on every
# exit, not on one path through the script: exit-code.txt was written by a trap that
# `trap cleanup EXIT` replaced at the VM stage, and win-evidence.txt only after the capture
# verdict, so a pass killed before that point (the stream gate kills every lane at boot) shipped
# neither, and harness.yml:516 lists win-evidence.txt in the artifact, so a missing file read as
# "never created". Both are written from the one exit path below, whatever the reason.
DIE_REASON=""

# The guest's own clock, scoped to the image stage: the console's [seconds] prefix, which is the
# same source milestone() already records beside the host clock. Empty when nothing is readable.
# Every A9 boundary and the settle wait read this one function, so there is one clock in the pass
# and not two that can disagree.
# Which instrument produced the last reading: adb or serial. Recorded with every boundary and every
# settle line, so a reader can always tell which clock a number came from.
GUEST_CLOCK_SOURCE=""

record_clock_source() { # outdir source - the provenance of every clock read, in the record
  # guest_uptime_now() runs inside $( ), so a variable it sets never reaches the caller: the settle
  # printed "clock unknown" on run 51007305295 while reading the guest's own adb clock. The source
  # goes to a file for that reason, and the settle reads the last line back.
  local out=$1 src=${2:-none}
  [ -n "$out" ] || return 0
  printf '%s\t%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$src" >> "$out/clock-sources.txt"
}

guest_clock_source() { # -> the source of the most recent clock read (adb|serial|none)
  local out=${OUT:-} src
  [ -n "$out" ] || { printf 'none'; return 0; }
  src=$(tail -1 "$out/clock-sources.txt" 2>/dev/null | cut -f2 || true)
  printf '%s' "${src:-none}"
}

guest_uptime_now() { # -> guest uptime in seconds on stdout, or nothing
  local out=${OUT:-} start=0 total partial guest="" up=""
  GUEST_CLOCK_SOURCE=""
  # Primary: the guest's own uptime, over adb. This is the guest clock itself and it keeps moving when
  # the kernel stops printing, which the serial prefix does not: on run 50992072790 the last line the
  # kernel wrote was at 395.328837 s and the prefix then froze, so a settle waiting on it could never
  # end while the guest was still running. Moos ruled on 2026-12-22: adb primary, serial fallback,
  # source recorded.
  if [ -n "${ADB_SERIAL:-}" ]; then
    # 10 s was too tight on a TCG guest: a shell spawn under load can take longer than that, and a
    # timeout looks exactly like a dead instrument. Run 51007305295 lost this clock that way while
    # the logcat stream on the same adb connection kept delivering.
    #
    # One attempt was the defect behind run 51033133420. At 11:22:24Z the single
    # `adb shell cat /proc/uptime` came back with nothing while the adb logcat capture on the same
    # connection kept delivering about 260 bytes a second, and one miss dropped the settle two
    # rungs onto an instrument fed by the console that had just gone quiet. Ask more than once, and
    # write every miss into clock-sources.txt as `adb-miss` so the record shows the retries and not
    # only whichever source answered last.
    #
    # The retry is bounded twice, and both bounds are deliberate: GUEST_CLOCK_ATTEMPTS caps how
    # many times we ask, and GUEST_CLOCK_RETRY_BUDGET_S caps what the asking may cost. A retry that
    # cannot fit inside the budget is not attempted, so a hanging adb spends at most the budget and
    # then falls through; an adb that answers "nothing" quickly still gets every attempt.
    local attempt=1 attempts=${GUEST_CLOCK_ATTEMPTS:-3} gap=${GUEST_CLOCK_RETRY_S:-30}
    local budget=${GUEST_CLOCK_RETRY_BUDGET_S:-90} began elapsed
    began=$(date +%s)
    while :; do
      up=$(timeout "${GUEST_CLOCK_TIMEOUT:-30}" adb -s "$ADB_SERIAL" shell cat /proc/uptime 2>/dev/null | tr -d '\r' | awk 'NR==1{print $1}' || true)
      case "${up:-}" in
        ''|*[!0-9.]*)
          record_clock_source "$out" adb-miss ;;
        *)
          record_clock_source "$out" adb; printf '%s' "$up"; return 0 ;;
      esac
      [ "$attempt" -ge "$attempts" ] && break
      elapsed=$(( $(date +%s) - began ))
      [ $(( elapsed + ${GUEST_CLOCK_TIMEOUT:-30} )) -gt "$budget" ] && break
      attempt=$((attempt + 1))
      sleep "$gap"
    done
  fi
  [ -n "$out" ] || return 0
  if [ -s "$out/image-serial-offset.txt" ]; then
    start=$(cat "$out/image-serial-offset.txt" 2>/dev/null || echo 0)
  fi
  total=$(stat -c %s "$out/serial.log" 2>/dev/null || echo 0)
  if [ "${total:-0}" -gt "${start:-0}" ]; then
    partial=$((total - start))
    [ "$partial" -le 65536 ] || partial=65536
    guest=$(tail -c "$partial" "$out/serial.log" 2>/dev/null | grep -aEo '^\[[[:space:]]*[0-9]+\.[0-9]+\]' | tail -1 | tr -d '[] ' || true)
    [ -n "${guest:-}" ] && GUEST_CLOCK_SOURCE=serial
  fi
  record_clock_source "$out" "${GUEST_CLOCK_SOURCE:-none}"
  printf '%s' "${guest:-}"
}

guest_epoch_now() { # -> the guest's own wall clock in seconds, from the logcat stream, or nothing
  local out=${OUT:-} last serial
  # Run 51018828085 died here: ADB_SERIAL was unset, so this returned nothing without trying, the
  # settle found no clock to switch to and failed at 857 s of the wait while the console capture was
  # demonstrably still flowing. The serial is defaulted the way the adb logcat step defaults it, and
  # a failure to answer is a failure, not a reason not to ask.
  serial=${ADB_SERIAL:-127.0.0.1:5555}
  # The third clock, and the only one that survived run 51007305295: adb's logcat stream kept
  # delivering guest-stamped lines for the whole freeze while `adb shell cat /proc/uptime` answered
  # nothing, and the serial prefix had stopped moving because the kernel had stopped printing. The
  # timestamps are the guest's own clock, they arrive over a connection that is demonstrably alive,
  # and -d -t 1 reads one line rather than the buffer.
  last=$(timeout "${GUEST_CLOCK_TIMEOUT:-30}" adb -s "$serial" logcat -d -v epoch -t 1 2>/dev/null \
    | tail -1 | awk 'NR==1{print $1}' || true)
  case "${last:-}" in ''|*[!0-9.]*) return 0 ;; esac
  record_clock_source "$out" logcat-epoch
  printf '%s' "$last"
}

guest_file_clock() { # <file> <state-prefix> <label> -> the guest's own clock from a capture file
  local file=$1 prefix=$2 label=$3 last off prev
  [ -s "$file" ] || return 0
  # The guest's own threadtime stamps: "12-22 09:57:47.123  1234  1234 I tag: msg". Reading a file
  # the pass is already writing is the whole point - it needs no adb, no year and no epoch, and it
  # works for a stream that is alive while another is dead.
  last=$(tail -c 262144 "$file" 2>/dev/null \
    | grep -aEo '^[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]+' | tail -1 || true)
  [ -n "${last:-}" ] || return 0
  last=$(awk -v s="$last" 'BEGIN{split(s,a," "); split(a[1],d,"-"); split(a[2],t,":");
    printf "%.3f", (d[1] * 31 + d[2]) * 86400 + t[1] * 3600 + t[2] * 60 + t[3]}')
  # Monotonic across midnight: the stamps carry no year, so a value that falls back by more than an
  # hour is the next day. Kept in files because every read is a command substitution.
  off=$(cat "$OUT/.${prefix}-clock-offset" 2>/dev/null || echo 0)
  prev=$(cat "$OUT/.${prefix}-clock-prev" 2>/dev/null || true)
  if [ -n "${prev:-}" ] && awk -v n="$last" -v p="$prev" 'BEGIN{exit !(n + 0 < p + 0 - 3600)}'; then
    off=$(awk -v o="${off:-0}" 'BEGIN{printf "%.0f", o + 86400}')
  fi
  printf '%s' "$last" > "$OUT/.${prefix}-clock-prev" 2>/dev/null || true
  printf '%s' "${off:-0}" > "$OUT/.${prefix}-clock-offset" 2>/dev/null || true
  record_clock_source "$OUT" "$label"
  awk -v n="$last" -v o="${off:-0}" 'BEGIN{printf "%.3f", n + o}'
}

guest_console_clock() { # -> the guest's own clock from the console capture; nothing if absent
  local out=${OUT:-} file=""
  # loki-logcat.py copies the guest's threadtime lines verbatim out of the console. Run 51018828085
  # failed while this file was still growing, which is why the instrument exists at all.
  for file in "$out/guest-logcat.txt" "$out/guest-logcat-private/hvc-console.log" "$out/hvc-console.log"; do
    [ -s "$file" ] && break
    file=""
  done
  [ -n "$file" ] || return 0
  guest_file_clock "$file" console console-logcat
}

guest_adb_file_clock() { # -> the guest's own clock from the adb logcat capture; nothing if absent
  local out=${OUT:-}
  # Run 51023913575 is why this rung exists and why it sits above the console one: at 10:38:37Z the
  # console stopped growing and the serial prefix froze with it, while adb's logcat stream kept
  # delivering for another 50 s. The console capture and the serial prefix die together, so a clock
  # read out of either cannot measure the freeze it is supposed to survive.
  guest_file_clock "$out/logcat-image.txt" logcat adb-logcat-file
}

# Append one A9 boundary, on that clock. A boundary whose guest clock cannot be read is left out
# and said so, never filled in from the host clock: the check then reports that phase's end as
# unknown, which is true, instead of reading a number nobody measured.
phase_mark() { # phase
  local phase=$1 guest
  guest=$(guest_uptime_now)
  if [ -z "${guest:-}" ]; then
    log "phase $phase: no guest clock readable in the image stage, so no boundary is written"
    return 0
  fi
  printf '%s\t%s\n' "$guest" "$phase" >> "$OUT/phases.txt"
  log "phase $phase at guest uptime ${guest}s"
}

# A9's settle phase: SETTLE_S seconds measured on the guest's own clock, starting at the
# boot-completed boundary. A host sleep is the wrong instrument - the guest can be up, wedged, or
# already rebooting while the host sleeps - so the wait reads the guest clock and ends when it has
# advanced past boot_completed by the budget. The host clock bounds only how long we are willing to
# wait for a guest that is not moving (the budget times SETTLE_HOST_FACTOR, plus SETTLE_GUARD_S),
# and it never decides the number A9 is judged on. Both clocks are printed at settle-started so a
# reader never has to infer which one a failure came from. Every failure here is named and says
# which of the two it was, so a settle
# that did not complete is a failure in the record rather than a boundary that quietly never came.
settle_phase() {
  # The factor's default is set here as well as at the top of the script, so this function is
  # self-sufficient: tests/phase-marks extracts settle_phase() on its own and runs it under
  # set -u, where a top-level default would not exist.
  local start end now host_start host_now next_progress prev="" stall=0 mode=uptime epoch_start="" epoch_end="" remaining console_start="" console_need="" clock_label="" console_reader=""
  # Self-sufficient on purpose: tests/phase-marks extracts this function and runs it alone
  # under set -u, so every input needs a default in here and not only at the top of the file.
  SETTLE_HOST_FACTOR="${SETTLE_HOST_FACTOR:-4}"
  SETTLE_OF_S="${SETTLE_OF_S:-1800}"
  SETTLE_TIER="${SETTLE_TIER:-}"
  start=$(guest_uptime_now)
  if [ -z "${start:-}" ]; then
    # The uptime clock was not readable at boot_completed. The logcat stream may still be, and a
    # settle measured from its first sample is worth more than no settle at all.
    epoch_start=$(guest_epoch_now)
    if [ -n "${epoch_start:-}" ]; then
      mode=epoch
      epoch_end=$(awk -v a="$epoch_start" -v b="$SETTLE_S" 'BEGIN{printf "%.3f", a + b}')
      end=$epoch_end
      milestone "$OUT" settle-clock-switched "the uptime clock was not readable at boot_completed; settling on the guest's logcat clock from ${epoch_start} to ${epoch_end}"
    else
      # Third rung: adb's logcat capture file, which survives the console going quiet.
      console_start=$(guest_adb_file_clock)
      clock_label="the adb logcat capture"; console_reader=adb
      if [ -z "${console_start:-}" ]; then
        console_start=$(guest_console_clock)
        clock_label="the console capture"; console_reader=console
      fi
      if [ -n "${console_start:-}" ]; then
        mode=console
        console_need=$SETTLE_S
        end=$console_need
        milestone "$OUT" settle-clock-switched "the uptime and adb clocks were not readable at boot_completed; settling on ${clock_label}, ${SETTLE_S}s of budget from ${console_start}s"
      else
        milestone "$OUT" settle-failed "the guest clock could not be read at boot_completed on any of the three instruments (serial prefix, adb logcat, console capture)"
        die "settle: the guest clock could not be read at boot_completed on any of the three instruments (serial prefix, adb logcat, console capture), so A9's ${SETTLE_S}s settle cannot be measured"
      fi
    fi
  else
    end=$(awk -v a="$start" -v b="$SETTLE_S" 'BEGIN{printf "%.3f", a + b}')
  fi
  host_start=$(date +%s)
  next_progress=$((host_start + 300))
  SETTLE_HOST_CAP_S=$(( SETTLE_S * SETTLE_HOST_FACTOR + SETTLE_GUARD_S ))
  milestone "$OUT" settle-clock "settling ${SETTLE_S} of A9's ${SETTLE_OF_S} guest seconds (tier ${SETTLE_TIER:-none}), host cap ${SETTLE_HOST_CAP_S}s at ${SETTLE_HOST_FACTOR}x, clock $(guest_clock_source)"
  if [ "$mode" = console ]; then
    milestone "$OUT" settle-started "budget ${SETTLE_S}s on ${clock_label}, ${console_need}s of guest time from ${console_start}s; host cap ${SETTLE_HOST_CAP_S}s"
    log "settle: waiting on ${clock_label} to advance ${console_need}s of guest time from ${console_start}s"
  elif [ "$mode" = epoch ]; then
    milestone "$OUT" settle-started "budget ${SETTLE_S}s on the guest's logcat clock, from ${epoch_start}s to ${epoch_end}s; host cap ${SETTLE_HOST_CAP_S}s"
    log "settle: waiting on the guest logcat clock to reach ${epoch_end}s (A9's +${SETTLE_S}s from ${epoch_start}s)"
  else
    milestone "$OUT" settle-started "budget ${SETTLE_S}s on the guest clock, from uptime ${start}s to ${end}s; host cap ${SETTLE_HOST_CAP_S}s"
    log "settle: waiting on the guest clock to reach ${end}s (A9's +${SETTLE_S}s after boot_completed at ${start}s)"
  fi
  while :; do
    if [ "$mode" = console ]; then
      if [ "$console_reader" = adb ]; then now=$(guest_adb_file_clock); else now=$(guest_console_clock); fi
      if [ -n "${now:-}" ] && awk -v n="$now" -v c="$console_start" -v r="$console_need" \
           'BEGIN{exit !((n + 0) - (c + 0) >= (r + 0))}'; then
        now=$(awk -v c="$console_start" -v r="$console_need" 'BEGIN{printf "%.3f", c + r}')
        break
      fi
    elif [ "$mode" = epoch ]; then
      now=$(guest_epoch_now)
      if [ -n "${now:-}" ] && awk -v n="$now" -v e="$epoch_end" 'BEGIN{exit !(n + 0 >= e + 0)}'; then
        break
      fi
    else
      now=$(guest_uptime_now)
      # A clock that stops moving while the guest is alive is a broken instrument, not a stopped
      # guest: three identical samples 45 s apart switch the settle onto the logcat clock with the
      # part of the budget already measured carried over, and say so.
      if [ -n "${now:-}" ] && [ "${now}" = "${prev:-}" ]; then
        stall=$((stall + 1))
      else
        stall=0
      fi
      if [ -z "${now:-}" ] || [ "$stall" -ge 3 ]; then
        epoch_start=$(guest_epoch_now)
        if [ -n "${epoch_start:-}" ]; then
          remaining=$(awk -v b="$SETTLE_S" -v d="${now:-$prev}" -v s="$start" 'BEGIN{r=b-(d-s); if(r<0)r=0; printf "%.3f", r}')
          epoch_end=$(awk -v a="$epoch_start" -v r="$remaining" 'BEGIN{printf "%.3f", a + r}')
          milestone "$OUT" settle-clock-switched "the uptime clock stopped at ${now:-nothing} after ${stall} identical samples; switching to the guest's logcat clock, ${remaining}s of budget left, from ${epoch_start}s to ${epoch_end}s"
          mode=epoch
          prev=""
          stall=0
          continue
        fi
        # Run 51018828085: the serial instrument froze at 1594.96 s and adb answered nothing, while
        # the console capture kept growing. The third rung is the one that was alive.
        console_start=$(guest_adb_file_clock)
        clock_label="the adb logcat capture"; console_reader=adb
        if [ -z "${console_start:-}" ]; then
          console_start=$(guest_console_clock)
          clock_label="the console capture"; console_reader=console
        fi
        if [ -n "${console_start:-}" ]; then
          remaining=$(awk -v b="$SETTLE_S" -v d="${now:-$prev}" -v s="$start" 'BEGIN{r=b-(d-s); if(r<0)r=0; printf "%.3f", r}')
          console_need=$remaining
          # Say why the rung before this one failed, not only which rung took over. A reader who
          # sees "switching to the console capture" alone cannot tell whether adb was asked once or
          # three times, and that difference is the whole repair: run 51033133420 dropped two rungs
          # on a single adb miss.
          switch_why="the uptime clock stopped at ${now:-nothing} after ${stall} identical samples"
          misses=$(grep -c 'adb-miss' "$OUT/clock-sources.txt" 2>/dev/null || true)
          case "${misses:-0}" in
            ''|0) switch_why="${switch_why} and adb returned nothing on its uptime poll" ;;
            1) switch_why="${switch_why} and adb returned nothing on its uptime poll (1 attempt, recorded adb-miss)" ;;
            *) switch_why="${switch_why} and adb returned nothing on its uptime poll (${misses} attempts, recorded adb-miss)" ;;
          esac
          # A console-fed rung inherits the console's silence, and the milestone has to say so: the
          # instrument that is carrying the wait is the one that went quiet in the first place.
          case "${console_reader:-}" in
            console) switch_why="${switch_why}; this rung is fed by the console capture, so it inherits the silence that stopped the other two" ;;
          esac
          milestone "$OUT" settle-clock-switched "${switch_why}; switching to ${clock_label}, ${remaining}s of budget left, from ${console_start}s"
          mode=console
          prev=""
          stall=0
          continue
        fi
        milestone "$OUT" settle-failed "the guest clock stopped being readable after $(( $(date +%s) - host_start ))s of the wait, on every instrument (serial prefix, the adb uptime poll after its retries, adb logcat epoch, adb logcat capture, console capture)"
        die "settle: the guest clock stopped being readable while settling (boot_completed ${start}s, target ${end}s) on every instrument (serial prefix, the adb uptime poll after its retries, adb logcat epoch, adb logcat capture, console capture), so the settle cannot be measured"
      fi
      prev=$now
      if awk -v n="$now" -v s="$start" 'BEGIN{exit !(n + 0 < s + 0)}'; then
        milestone "$OUT" settle-failed "guest clock went backwards, ${start}s -> ${now}s, which is a reboot"
        die "settle: the guest clock went backwards from ${start}s to ${now}s during the settle, so the guest rebooted and A9's ${SETTLE_S}s settle was not completed"
      fi
      if awk -v n="$now" -v e="$end" 'BEGIN{exit !(n + 0 >= e + 0)}'; then
        break
      fi
    fi
    host_now=$(date +%s)
    if [ $((host_now - host_start)) -ge "$SETTLE_HOST_CAP_S" ]; then
      milestone "$OUT" settle-failed "guest clock reached ${now:-nothing}s of ${end}s in $((host_now - host_start))s of host time, host cap ${SETTLE_HOST_CAP_S}s"
      die "settle: the guest clock ($(guest_clock_source)) reached ${now:-nothing}s of ${end}s after $((host_now - host_start))s of host time, at the host cap of ${SETTLE_HOST_CAP_S}s (${SETTLE_S}s of guest budget x ${SETTLE_HOST_FACTOR} + ${SETTLE_GUARD_S}s guard); the guest is not advancing and this is not a settle"
    fi
    if [ "$host_now" -ge "$next_progress" ]; then
      if [ "$mode" = console ]; then
        milestone "$OUT" settle-progress "guest clock advanced $(awk -v n="${now:-0}" -v c="$console_start" 'BEGIN{printf "%.3f", (n + 0) - (c + 0)}')s of ${console_need}s on ${clock_label}, $((host_now - host_start))s of host wait, clock $(guest_clock_source)"
      else
        milestone "$OUT" settle-progress "guest clock ${now:-unreadable}s of ${end}s on the ${mode} instrument, $((host_now - host_start))s of host wait, clock $(guest_clock_source)"
      fi
      next_progress=$((host_now + 300))
    fi
    sleep 15
  done
  phase_mark settle-end
  if [ "$mode" = console ]; then
    milestone "$OUT" settle-ended "guest clock ${now}s, ${console_need}s of guest time reached on ${clock_label}, $(( $(date +%s) - host_start ))s of host wait"
  else
    milestone "$OUT" settle-ended "guest clock ${now}s, ${SETTLE_S}s of budget reached on the ${mode} instrument, $(( $(date +%s) - host_start ))s of host wait"
  fi
}

write_exit_code() { # rc
  local reason="${DIE_REASON:-}"
  # A pass that ends without die() still failed for a reason, and that reason is usually in a record
  # the pass already wrote. Run 51033133420 ended rc=1 with reason="completed without die" while
  # results.json named the assertion that failed (boot_to_sys_boot_completed: sys.boot_completed
  # never became 1). An artifact that says only "completed without die" sends a reader to the log
  # tail to learn what the artifact should have said itself, so name it here, from the record.
  if [ -z "$reason" ] && [ "${1:-0}" != 0 ] && [ -s "$OUT/results.json" ]; then
    reason=$(FAILED_OUT="$OUT" python3 - <<'FAILED_PY' 2>/dev/null || true
import json, os
path = os.path.join(os.environ["FAILED_OUT"], "results.json")
try:
    doc = json.load(open(path))
except Exception:
    raise SystemExit(0)
for test in doc.get("tests", []) or []:
    if test.get("status") != "fail":
        continue
    detail = test.get("detail")
    note = detail.get("note") if isinstance(detail, dict) else detail
    print("tests: %s failed%s" % (test.get("name"), (": " + str(note)) if note else ""))
    break
FAILED_PY
)
  fi
  { echo "rc=$1"; echo "reason=${reason:-completed without die}"; echo "at=$(date -u +%Y-%m-%dT%H:%M:%SZ)"; } > "$OUT/exit-code.txt" 2>/dev/null || true
  write_verdict "$1"
}

# B13 and C17 are about a verdict document: present, parseable, whole, and consistent with the
# pass that wrote it. The pass has never written one - exit-code.txt says how it ended and
# phases.txt says when - so this is that document, written on every exit path including a failed
# one, and written atomically: a temporary file in the same directory, renamed into place, so a
# reader never opens a half-written verdict. The schema is this writer's contract, and
# checks/check_verdict.py decides it.
write_verdict() { # rc
  VERDICT_RC=$1 VERDICT_OUT="$OUT" python3 - <<'VERDICT_PY' 2>/dev/null || true
import json, os, pathlib, datetime
out = pathlib.Path(os.environ["VERDICT_OUT"])
rc = int(os.environ["VERDICT_RC"])

def marks():
    found = {}
    path = out / "phases.txt"
    if path.is_file():
        for line in path.read_text(errors="replace").split("\n"):
            text = line.strip()
            if not text or text.startswith("#"):
                continue
            parts = text.split()
            if len(parts) == 2:
                try:
                    found[parts[1]] = float(parts[0])
                except ValueError:
                    pass
    return found

def span(found, first, last):
    if first in found and last in found:
        return round(found[last] - found[first], 3)
    return None

def last_field(path, key, sep="="):
    if not path.is_file():
        return ""
    for line in reversed(path.read_text(errors="replace").split("\n")):
        if line.startswith(key + sep):
            return line.split(sep, 1)[1].strip()
    return ""

found = marks()
gate = out / "stream-gate.log"
hardstop = gate.is_file() and "HARNESS-STREAM-HARDSTOP" in gate.read_text(errors="replace")
verdict = "PASS" if rc == 0 else ("LOG_BRANCH_STALLED" if hardstop else "FAIL")
clock = ""
sources = out / "clock-sources.txt"
if sources.is_file():
    lines = [line for line in sources.read_text(errors="replace").split("\n") if line.strip()]
    clock = lines[-1].split("\t")[-1].strip() if lines else ""
doc = {
    "schema": "verdict/1",
    "run_id": os.environ.get("GITHUB_RUN_ID", "local"),
    "variant": os.environ.get("VARIANT") or out.name.replace("out-", ""),
    "verdict": verdict,
    "rc": rc,
    "reason": last_field(out / "exit-code.txt", "reason"),
    "decided_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    "phases": {
        "boot_s": span(found, "vm-start", "boot-completed"),
        "settle_s": span(found, "boot-completed", "settle-end"),
        "pass_s": span(found, "vm-start", "pass-end"),
    },
    "settle_tier": last_field(out / "settle-tier.txt", "tier") or None,
    "guest_clock": clock or None,
}
tmp = out / "verdict.json.tmp"
tmp.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")
os.replace(tmp, out / "verdict.json")
VERDICT_PY
}

# The artifact has to answer the race's own questions without a person remembering which file to
# open: the window verdict, the frame line, the file itself and the pixel decision, each present
# or explicitly absent. A run that never printed one of them says so here rather than staying
# silent, because silence is what let a blank frame and a serial.log-only gate line both pass for
# evidence.
win_evidence() { # outdir (defaults to $OUT)
  local out=${1:-${OUT:-}} wl pl el sl fl rl nl px
  [ -n "$out" ] || return 0
  {
    echo "# win evidence, run ${GITHUB_RUN_ID:-local} variant=$(basename "$out" | sed 's/^out-//')"
    wl=$(grep -a 'HARNESS-WIN-WINDOW attempt=' "$out/serial.log" 2>/dev/null | tail -1 || true)
    pl=$(grep -a 'HARNESS-WIN-PNG ' "$out/serial.log" 2>/dev/null | tail -1 || true)
    el=$(grep -a 'HARNESS-WIN-FRAME-EMPTY' "$out/serial.log" 2>/dev/null | tail -1 || true)
    sl=$(grep -a 'HARNESS-WIN-SURFACE' "$out/serial.log" 2>/dev/null | tail -1 || true)
    fl=$(grep -a 'HARNESS-WIN-FOCUS' "$out/serial.log" 2>/dev/null | tail -1 || true)
    rl=$(grep -a 'HARNESS-WIN-ACTIVITY' "$out/serial.log" 2>/dev/null | tail -1 || true)
    nl=$(grep -a 'HARNESS-WIN-settings-not-resumed' "$out/serial.log" 2>/dev/null | tail -1 || true)
    echo "window_line: ${wl:-ABSENT - the guest never printed HARNESS-WIN-WINDOW}"
    echo "png_line: ${pl:-ABSENT - the guest never printed HARNESS-WIN-PNG}"
    echo "frame_empty: ${el:-none}"
    echo "surfaces: ${sl:-ABSENT}"
    # The focus fact, in this file and not only in the log: a reader must be able to tell a page
    # that never resumed from a page that resumed and was not drawn.
    echo "activity_line: ${rl:-ABSENT - the guest never printed HARNESS-WIN-ACTIVITY}"
    echo "focus_line: ${fl:-ABSENT - the guest never printed HARNESS-WIN-FOCUS}"
    echo "resumed_rejects: ${nl:-none}"
    if [ -s "$out/hostshare/guest-settings.png" ]; then
      echo "png_file: hostshare/guest-settings.png bytes=$(wc -c < "$out/hostshare/guest-settings.png") sha256=$(sha256sum "$out/hostshare/guest-settings.png" | cut -d' ' -f1)"
    else
      echo "png_file: ABSENT - nothing arrived at hostshare/guest-settings.png"
    fi
    echo "capture_rc: ${CAPTURE_RC:-0}"
    # A checker on the other side cannot be expected to know our milestone wording, so the verdict
    # is printed as a token as well as with its evidence: pixel_check=pass|fail|absent. pass needs
    # the checker's own exit code to be 0: a checker that never ran (rc=4/5) is not a pass however
    # the milestone is worded.
    # A frame that is not the window the capture was for is not a page. Run 51033133420 recorded
    # window_state=missing component=none with the launcher focused, and the pixel gate called that
    # frame "clean-page" and passed it - a verdict about whatever was grabbed, read as a verdict
    # about Settings. The pixel check only means something about the frame it ran on, so it is
    # refused, by name, when the window the capture asked for was never found.
    px=$(grep -a 'win-png-pixels ' "$out/milestones.txt" 2>/dev/null | tail -1 || true)
    case "${wl:-}" in
      ""|*state=missing*)
        if [ -n "$px" ]; then
          if [ -z "${wl:-}" ]; then
            echo "pixel_check=fail detail=no-window-line: the guest never printed HARNESS-WIN-WINDOW, so the pixel verdict describes whatever frame was captured, not the page this row asks about ($(printf '%s' "$px" | cut -c1-200))"
          else
            echo "pixel_check=fail detail=window_state=missing: no real Settings window was found, so the pixel verdict describes whatever frame was captured, not the page this row asks about ($(printf '%s' "${wl:-}" | cut -c1-160))"
          fi
        else
          echo "pixel_check=absent detail=no pixel verdict recorded for this run"
        fi
        ;;
      *)
        if [ -n "$px" ]; then
          case "$px" in
            *' rc=0 '*) echo "pixel_check=pass detail=$(printf '%s' "$px" | cut -c1-240)" ;;
            *)          echo "pixel_check=fail detail=$(printf '%s' "$px" | cut -c1-240)" ;;
          esac
        elif grep -qa 'win-png-pixels-rejected' "$out/milestones.txt" 2>/dev/null; then
          echo "pixel_check=fail detail=$(grep -a 'win-png-pixels-rejected' "$out/milestones.txt" | tail -1 | cut -c1-240)"
        else
          echo "pixel_check=absent detail=no pixel verdict recorded for this run"
        fi
        ;;
    esac
    echo "stream_gate: $(grep -a 'stream-gate ' "$out/milestones.txt" 2>/dev/null | tail -1 | cut -c1-300 || echo 'ABSENT - no stream-gate milestone')"
  } > "$out/win-evidence.txt" 2>/dev/null || true
}

# The one exit path. rc is taken before anything else runs and `set +e` follows it, so a failing
# grep in here cannot change the status the pass exits with.
on_exit() {
  local rc=$?
  set +e
  write_exit_code "$rc"
  [ -n "${OUT:-}" ] && phase_mark pass-end
  [ -n "${OUT:-}" ] && win_evidence "$OUT"
  [ -n "${LOGCAT_PID:-}" ] && kill "$LOGCAT_PID" 2>/dev/null
  if declare -F cleanup >/dev/null 2>&1; then cleanup; fi
  return 0
}
trap on_exit EXIT

# B12: the log agent is read-only on logs/ and writable on replies/ only, and that has to be
# proven on this host before the lane starts. The probe writes its attempts to acl-probe.txt and
# to milestones.txt (the lane's own log), and a probe that does not hold stops the pass here.
./acl-probe.sh "$OUT" || die "ACL-PROBE: the log agent's write contract does not hold on this host: $(tail -1 "$OUT/acl-probe.txt" 2>/dev/null)"
milestone "$OUT" acl-probe-ok "$(tail -1 "$OUT/acl-probe.txt" 2>/dev/null)"

# C11: the log agent is a different party from this lane, proven on this host before the lane runs:
# a dedicated unprivileged user, denied logs/, given replies/, with the uid it was refused for
# recorded beside the uid the agent runs as. A lane that cannot establish that does not start.
#
# Only when the log agent is on. C11's row is "cross-party log agent always", so with the agent off
# there is no party to separate and no probe to run: CHK-C11-PARTY then reports PARTY-NOT-RECORDED
# at exit 2, which is "cannot decide", not a lane that failed. Running the probe anyway would make
# every lane red until the switch is turned on, and a check that is red for a reason nobody chose is
# a check people learn to ignore.
if [ -n "${LOGAGENT_CAPTURES:-}" ] || [ "${HARNESS_LOGAGENT:-off}" = on ]; then
  ./party-probe.sh "$OUT" || die "PARTY-PROBE: the log agent's party separation does not hold on this host: $(tail -1 "$OUT/party-probe.txt" 2>/dev/null)"
  milestone "$OUT" party-probe-ok "$(tail -1 "$OUT/party-probe.txt" 2>/dev/null)"
else
  milestone "$OUT" party-probe-off "the log agent is off for this lane, so there is no party to separate and C11 is not in play"
fi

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
  # Keep the zip: the cache stores it, and fetch_verified re-checks the pinned SHA256 on every
  # run, so a restored cache entry either matches the pin or fails the run.
  unzip -o -q "$WORK/vm.zip" -d "$WORK/vm"
fi
VMDATA="$WORK/vm/LineageOS_on_arm64.utm/Data"
cp -f "$VMDATA/efi_vars.fd" "$OUT/efi_vars.fd"
cp --sparse=always -f "$VMDATA/vda.qcow2" "$OUT/vda.qcow2"
qemu-img create -f qcow2 "$OUT/vdb.qcow2" 8G >/dev/null
patch_vm_cmdline "$OUT/vda.qcow2" "$OUT"

cleanup() {
  touch "$OUT/live-state/stop-console-stream" 2>/dev/null || true
  if [ -n "${GUEST_LOGCAT_PID:-}" ]; then
    # Stop the VM first so the shipper drains a finite backlog before cleanup.
    qemu_stop "$OUT" || true
    touch "$OUT/live-state/stop-guest-logcat"
    for _ in 1 2 3 4 5 6 7 8; do
      kill -0 "$GUEST_LOGCAT_PID" 2>/dev/null || break
      sleep 1
    done
    if kill -0 "$GUEST_LOGCAT_PID" 2>/dev/null; then
      printf 'logcat collector did not finish its final drain; counts may be partial\n' >> "$OUT/guest-logcat-status.txt"
    fi
  fi
  # Background helpers (fail-fast, log-reader, console-tap, screen-server, win-capture, adb
  # logcat, cloudflared) inherit this step's stdout. A step does not end until that pipe closes,
  # so one alive helper hangs the job after the pass has already finished its work.
  pkill -P $$ 2>/dev/null || true
  for f in "$OUT"/*.pid; do [ -f "$f" ] && kill "$(cat "$f" 2>/dev/null)" 2>/dev/null || true; done
  qemu_stop "$OUT" || true
  # qemu_stop sends the monitor quit, then TERM, then KILL, and does not check that the guest
  # died. A guest that survives the pass keeps the step from ending, so the upload steps never
  # run and the artifact is lost with the runner (run 50782473606: the pass stopped publishing
  # at 11:31:27Z, the guest was still logging at 11:41Z). Verify, escalate, and record it.
  qpid=$(cat "$OUT/qemu.pid" 2>/dev/null || true)
  if [ -n "${qpid:-}" ] && kill -0 "$qpid" 2>/dev/null; then
    kill -9 "$qpid" 2>/dev/null || true
    sleep 1
    if kill -0 "$qpid" 2>/dev/null; then
      milestone "$OUT" cleanup-qemu-survived "qemu pid $qpid still alive after SIGKILL"
    else
      milestone "$OUT" cleanup-qemu-reaped "qemu pid $qpid survived qemu_stop, killed with SIGKILL"
    fi
  fi
  pkill -9 -P $$ 2>/dev/null || true
}

# adb authorization is the difference between a listening socket and control: adbd runs with
# ro.adb.secure=1, so the host is `unauthorized` until its public key is in the guest's
# /data/misc/adb/adb_keys. The key goes over the 9p share the guest already writes its PNG into.
mkdir -p "$OUT/hostshare"
ADB_KEY="${HOME:-/root}/.android/adbkey"
if [ ! -f "$ADB_KEY" ] || [ ! -f "$ADB_KEY.pub" ]; then
  mkdir -p "$(dirname "$ADB_KEY")"
  adb keygen "$ADB_KEY" >/dev/null 2>&1 || log "warning: adb keygen failed; adb will stay unauthorized"
fi
if [ -f "$ADB_KEY.pub" ]; then
  cp -f "$ADB_KEY.pub" "$OUT/hostshare/adbkey.pub"
  ADB_KEY_FP=$(ssh-keygen -lf "$ADB_KEY.pub" 2>/dev/null | awk '{print $2}' || echo unreadable)
  milestone "$OUT" adb-host-key "fingerprint=${ADB_KEY_FP:-unreadable} source=$ADB_KEY.pub share=hostshare/adbkey.pub"
else
  ADB_KEY_FP=absent
  milestone "$OUT" adb-host-key "absent: no $ADB_KEY.pub, so adb will report unauthorized"
fi

log "booting the guest straight into fastbootd"
qemu_start "$OUT"
nohup python3 ./runner-vitals.py "$OUT" > "$OUT/runner-vitals.stderr" 2>&1 &
echo $! > "$OUT/runner-vitals.pid"
# React to the log instead of waiting out a budget: a fatal line ends this pass at once.
nohup ./fail-fast.sh "$OUT" "$OUT/serial.log" "$$" > "$OUT/fail-fast.log" 2>&1 &
echo $! > "$OUT/fail-fast.pid"
# The guest console goes to #logs as events plus a 60s heartbeat, so a lane can be read live
# instead of after the job ends. Needs SLACK_WEBHOOK_URL in the environment.
mkdir -p "$OUT/live-state"
nohup ./console-stream.sh "$OUT" "${GITHUB_RUN_ID:-norun}" "${VARIANT:-lane}" > "$OUT/console-stream.out" 2>&1 &
echo $! > "$OUT/console-stream.pid"
# And a reader over the whole stream, not just the error patterns: every line is classified
# and a digest goes out every minute.
nohup python3 ./log-reader.py "$OUT" "$VARIANT" "$OUT/serial.log" > "$OUT/log-reader.log" 2>&1 &
echo $! > "$OUT/log-reader.pid"

# HARD GATE (Sherbo, Telegram 201500824 at 04:01): nothing is flashed, booted for test or captured
# until both log streams are proven live, and a stream that ends mid-attempt stops the attempt.
# Run 50707537548 looked healthy while its guest logcat had been dead for 23 minutes; that is the
# failure this refuses to repeat.
# The FAIL must name what actually stopped the pass. fail-fast.sh TERMs this process on the first
# fatal line it matches in serial.log and records that line in $OUT/fatal.txt. The trap used to
# blame the stream gate unconditionally, so run 50871278620 reported "a log stream ended
# mid-attempt" for a pass that fail-fast had stopped on "Encryption failed" nine minutes earlier,
# while bash held the trap until the guest gate's command substitution returned.
on_term() {
  # The FAIL has to name what actually stopped the pass. Two different halts can be true at once -
  # B15's Loki shipper and C4's feed push - so both are named, in one die, and neither is blamed on
  # a log stream: the stream was fine, the record of it was not.
  local why=""
  if [ -f "$OUT/live-state/loki-halt" ]; then
    why="LOKI-PUSH halted: $(tr '\n' ' ' < "$OUT/live-state/loki-halt")"
  fi
  if [ -f "$OUT/live-state/push-halt" ]; then
    why="${why:+$why; }PUSH-HALT: $(tr '\n' ' ' < "$OUT/live-state/push-halt")"
  fi
  [ -n "$why" ] && die "$why"
  if [ -s "$OUT/fatal.txt" ]; then
    die "HARNESS-STREAM-GATE attempt stopped by fail-fast on: $(head -1 "$OUT/fatal.txt")"
  fi
  die "HARNESS-STREAM-GATE attempt stopped: a log stream ended mid-attempt; see stream-gate.log"
}
trap on_term TERM
if ! HOST_GATE=$(./stream-gate.sh host "$OUT" 240); then
  printf '%s\n' "$HOST_GATE" >> "$OUT/stream-gate.log"
  die "$HOST_GATE - nothing was flashed and no test ran"
fi
log "$HOST_GATE"
milestone "$OUT" stream-gate-host "$(./stream-gate.sh state "$OUT")"
# The guest stream cannot be proven here: the writer lives in the image's vendor and the base VM
# runs none of our services - 50707537548's serial.log holds 0 HARNESS- lines before the flash
# boundary and 65 after it, and its hvc-console.log holds nothing but the image boot's logcat. So
# the guest gate is placed at the first moment a guest stream can exist, the instant the image
# boots, before the boot wait, before the capture and before any test.

# Optional, off by default: a human-drivable view of the guest (a browser screen over adb, a
# public cloudflared quick tunnel, a watcher taking frames). The goal is a pipeline nobody
# watches, and a public tunnel per run is a security surface and a stall source, so it only
# starts when a run asks for it with screen: on.
if [ "${SCREEN:-off}" = on ]; then
  nohup python3 ./screen-server.py 8099 "$ADB_SERIAL" > "$OUT/screen-server.log" 2>&1 &
  echo $! > "$OUT/screen-server.pid"
  nohup timeout 90 ./screen-expose.sh "$OUT" "$VARIANT" 8099 "$VARIANT QEMU guest ($ADB_SERIAL)" || true
  nohup ./watch-device.sh "$OUT" "$ADB_SERIAL" 10 "$$" > "$OUT/watch.log" 2>&1 &
  echo $! > "$OUT/watch.pid"
fi

# The per-run nonce. It goes into the vendor image we flash, the guest prints it from its own
# rc, and the boot gate below refuses to accept boot_completed until it has seen this value.
RUN_NONCE="${GITHUB_RUN_ID:-local}-$(head -c 4 /dev/urandom | od -An -tx1 | tr -d ' \n')"
export RUN_NONCE
milestone "$OUT" run-nonce "RUN_NONCE=$RUN_NONCE"
milestone "$OUT" dispatch-flags "INSECURE_ADB=${INSECURE_ADB:-unset} SELINUX=${SELINUX_MODE:-unset} HW_TIMEOUT_MULTIPLIER=${HW_TIMEOUT_MULTIPLIER:-unset} STAGE_BASE_BOOT=${STAGE_BASE_BOOT:-unset} STAGE_ADB_TRIES=${STAGE_ADB_TRIES:-unset}"
milestone "$OUT" host-budgets "factor ${HOST_BUDGET_FACTOR}: base-boot ${STAGE_BASE_BOOT_PLAN}->${STAGE_BASE_BOOT}s fastboot ${STAGE_FASTBOOT_PLAN}->${STAGE_FASTBOOT}s wipe ${STAGE_WIPE_PLAN}->${STAGE_WIPE}s flash ${STAGE_FLASH_PLAN}->${STAGE_FLASH}s image-boot ${STAGE_IMAGE_BOOT_PLAN}->${STAGE_IMAGE_BOOT}s tests ${STAGE_TESTS_PLAN}->${STAGE_TESTS}s; settle ${SETTLE_S}s of ${SETTLE_OF_S}s guest (tier ${SETTLE_TIER}), host cap $(( SETTLE_S * SETTLE_HOST_FACTOR + SETTLE_GUARD_S ))s"

# The base boot, then one adb command. The bootloader control block is a dead end on this ROM:
# first-stage init ignores it (fnb1 booted Android with the block written and no
# force_normal_boot in its cmdline). The route that reaches the flash is the one the other side
# uses: boot the base Android, `adb reboot fastboot`, flash. Everything else the base boot used
# to do over adb - the fstab rewrite, the vndk pin, the harness injection - now happens offline
# in the fetched vendor image, so adb is needed for exactly one command.
if [ "$MODE" != probe ]; then
  wait_for_boot "$OUT" "$STAGE_BASE_BOOT" base-vm || die "the base VM never reached boot_completed within ${STAGE_BASE_BOOT}s (see serial.log)"
fi

# A healthy base boot fires the ro.debuggable=1 actions in its first eleven seconds: 3 of them in
# 50758454986 (first at t=6.4) and 5 in 50746900288 (first at t=11.4). Zero of them after minutes
# of serial is not a slow boot, it is a different boot: 50773208489 ran 632 seconds with none,
# started adbd only at t=544, and then failed the adb window as if the host were at fault. So the
# count and the first occurrence are evidence in the artifact, and zero fails the stage here rather
# than after the adb window.
debuggable_state() {
  local out=$1 count first last
  count=$(grep -ac 'ro\.debuggable=1' "$out/serial.log" 2>/dev/null || true)
  first=$(grep -a 'ro\.debuggable=1' "$out/serial.log" 2>/dev/null | head -1 |
          sed -nE 's/^\[[[:space:]]*([0-9]+\.[0-9]+)\].*/\1/p')
  last=$(grep -aoE '^\[[[:space:]]*[0-9]+\.[0-9]+\]' "$out/serial.log" 2>/dev/null | tail -1 | tr -dc '0-9.')
  printf 'debuggable-actions=%s first-debuggable=%s serial-last=%s' "${count:-0}" "${first:-none}" "${last:-none}"
}
# Which reading is true - the property was never 1 in this boot, or it was set after init had
# already evaluated the ro.debuggable=1 triggers - is not decidable from the serial alone. So take
# the guest's own answer while it is still reachable, and the host's kernel append whether it is or
# not: if the append carries androidboot.debuggable=1 and the guest says ro.debuggable=0, the
# override is inside the guest; if the guest says 1 and the actions still did not fire, the trigger
# evaluation is the fault, not the value.
boot_props() {
  local out=$1 gc gd gt gs
  if timeout 10 adb -s "$ADB_SERIAL" shell 'echo ADBPROBE' 2>/dev/null | tr -d '\r' | grep -q ADBPROBE; then
    gc=$(timeout 10 adb -s "$ADB_SERIAL" shell 'cat /proc/cmdline' 2>/dev/null | tr -d '\r' | head -1 | cut -c1-200 || true)
    gd=$(timeout 10 adb -s "$ADB_SERIAL" shell 'getprop ro.debuggable' 2>/dev/null | tr -d '\r' | head -1 || true)
    gt=$(timeout 10 adb -s "$ADB_SERIAL" shell 'getprop ro.build.type' 2>/dev/null | tr -d '\r' | head -1 || true)
    gs=$(timeout 10 adb -s "$ADB_SERIAL" shell 'getprop ro.secure' 2>/dev/null | tr -d '\r' | head -1 || true)
    printf 'guest=reachable guest-cmdline=%s ro.debuggable=%s ro.build.type=%s ro.secure=%s' \
      "${gc:-none}" "${gd:-none}" "${gt:-none}" "${gs:-none}"
  else
    printf 'guest=unreachable'
  fi
}
# The kernel cmdline is the guest's own statement of how it was launched, and it is printed to the
# console we already capture - no adb, no ESP, no extra field. Two flags in it come straight from
# the workflow inputs: insecure_adb=on adds androidboot.insecure_adb=1 and selinux=permissive adds
# androidboot.selinux=permissive (scripts/lib.sh). With insecure_adb off the base VM comes up with
# sys.usb.config=none, adbd never starts and adb never answers - four lanes on 2026-12-21 were
# dispatched that way and all four died at adb-base-ready, while the ro.debuggable=1 actions never
# fired either. That is a dispatch error, not a boot failure, so it is named as one here, before
# the debuggable check can blame the boot for it.
kernel_cmdline() {
  local out=$1
  grep -am1 'Kernel command line:' "$out/serial.log" 2>/dev/null | sed -E 's/^.*Kernel command line: //' || true
}
CMDLINE=$(kernel_cmdline "$OUT")
if [ -z "$CMDLINE" ]; then
  # A boot that died before the kernel printed its command line has not told us anything about the
  # dispatch flags. Saying "booted without androidboot.insecure_adb=1" here would be the same class
  # of mistake as blaming the boot for a missing input, one layer down: name the absent line.
  milestone "$OUT" base-cmdline "unavailable: the serial carries no 'Kernel command line:' line"
  die "the serial carries no 'Kernel command line:' line, so the boot never reached the point of printing it and the dispatch flags cannot be judged; this is not a missing-flag error; state: $(debuggable_state "$OUT")"
fi
case " $CMDLINE " in
  *" androidboot.insecure_adb=1 "*) CMDLINE_ADB=yes ;;
  *) CMDLINE_ADB=no ;;
esac
case " $CMDLINE " in
  *" androidboot.selinux=permissive "*) CMDLINE_SELINUX=permissive ;;
  *) CMDLINE_SELINUX=enforcing ;;
esac
milestone "$OUT" base-cmdline "insecure_adb=$CMDLINE_ADB selinux=$CMDLINE_SELINUX dispatched_insecure_adb=${INSECURE_ADB:-unset} dispatched_selinux=${SELINUX_MODE:-unset} cmdline=$(printf '%s' "$CMDLINE" | cut -c1-400)"
if [ "$CMDLINE_ADB" != yes ]; then
  die "the base VM booted without androidboot.insecure_adb=1 in its kernel cmdline: that is a dispatch input (insecure_adb=on), not a boot failure - with the flag off the base VM comes up with sys.usb.config=none, adbd never starts and adb never answers; dispatched INSECURE_ADB=${INSECURE_ADB:-unset} SELINUX=${SELINUX_MODE:-unset}; cmdline: $(printf '%s' "$CMDLINE" | cut -c1-300)"
fi

DBG_STATE=$(debuggable_state "$OUT")
BOOT_PROPS=$(boot_props "$OUT")
milestone "$OUT" base-debuggable "$DBG_STATE $BOOT_PROPS"
DBG_COUNT=$(printf '%s' "$DBG_STATE" | sed -nE 's/.*debuggable-actions=([0-9]+).*/\1/p')
DBG_LAST=$(printf '%s' "$DBG_STATE" | sed -nE 's/.*serial-last=([0-9.]+|none).*/\1/p')
if [ "${DBG_COUNT:-0}" -eq 0 ] && [ "${DBG_LAST:-none}" != none ] &&
   awk "BEGIN{exit !(${DBG_LAST} >= 120)}"; then
  die "the base VM fired no ro.debuggable=1 action in ${DBG_LAST}s of serial: healthy base boots fire them in their first eleven seconds, so this is a different boot, not a slow one; state: $DBG_STATE"
fi

ADB_READY=no
for _ in $(seq 1 "${STAGE_ADB_TRIES:-18}"); do
  case "$ADB_SERIAL" in *:*) timeout 10 adb connect "$ADB_SERIAL" >/dev/null 2>&1 || true ;; esac
  if timeout 15 adb -s "$ADB_SERIAL" shell 'echo ADB-READY' 2>/dev/null | tr -d '\r' | grep -q ADB-READY; then ADB_READY=yes; break; fi
  sleep 10
done
milestone "$OUT" adb-base-ready "$ADB_READY after at most $(( ${STAGE_ADB_TRIES:-18} * 10 ))s of bounded reconnects"
# Why adb is not answering has to be in the artifact, not inferred later from a console tail.
# adbd only starts when the guest's USB config says adb, so record what the base VM decided.
usb_state() {
  local out=$1 line
  line=$(grep -aoE 'init: processing action \(sys\.usb\.config=[a-z,]+[^)]*\)' "$out/serial.log" 2>/dev/null | tail -1)
  printf 'sys-usb-config=%s' "${line:-unobserved}"
  printf ' adbd-start=%s' "$(grep -ac "init: starting service 'adbd'" "$out/serial.log" 2>/dev/null || true)"
  printf ' adbd-stopped-actions=%s' "$(grep -ac 'init.svc.adbd=stopped' "$out/serial.log" 2>/dev/null || true)"
  printf ' debuggable-actions=%s' "$(grep -ac 'ro.debuggable=1' "$out/serial.log" 2>/dev/null || true)"
  printf ' format-userdata=%s' "$(grep -ac 'mke2fs: Creating filesystem' "$out/serial.log" 2>/dev/null || true)"
}
milestone "$OUT" base-usb-state "$(usb_state "$OUT")"
if [ "$ADB_READY" != yes ]; then
  cp -f "$OUT/serial.log" "$OUT/serial-base-stage.log" 2>/dev/null || true
  milestone "$OUT" adb-base-unavailable "adb never answered in the base VM after $(( ${STAGE_ADB_TRIES:-18} * 10 ))s: $(usb_state "$OUT")"
  die "adb never answered in the base VM after $(( ${STAGE_ADB_TRIES:-18} * 10 ))s, so fastbootd cannot be asked for; nothing was flashed; usb state: $(usb_state "$OUT")"
fi

# `fastboot fetch vendor` needs a fetch command this fastbootd does not have, and without the
# patched vendor fstab the image under test dies at t=64 with `Encryption failed`, which fail-fast
# correctly treats as fatal. So take vendor from the base VM we already control, before the reboot:
# dd it out of the mapper and pull it over adb. Same file the fetch would have produced.
if [ "${FSTAB_MODE:-patch}" = patch ] && [ ! -s "$OUT/vendor.img" ]; then
  milestone "$OUT" vendor-pull
  timeout 300 adb -s "$ADB_SERIAL" shell 'dd if=/dev/block/mapper/vendor of=/data/local/tmp/vendor.img bs=1M 2>&1 | tail -1' > "$OUT/vendor-pull.log" 2>&1 || true
  timeout 300 adb -s "$ADB_SERIAL" pull /data/local/tmp/vendor.img "$OUT/vendor.img" >> "$OUT/vendor-pull.log" 2>&1 || true
  if [ -s "$OUT/vendor.img" ]; then
    milestone "$OUT" vendor-pulled "$(stat -c %s "$OUT/vendor.img") bytes over adb from /dev/block/mapper/vendor"
  else
    milestone "$OUT" vendor-pull-failed "$(tail -2 "$OUT/vendor-pull.log" 2>/dev/null | tr '\n' ' ' | cut -c1-220)"
  fi
fi
milestone "$OUT" reboot-to-fastbootd "budget ${STAGE_FASTBOOT}s"
timeout 60 adb -s "$ADB_SERIAL" reboot fastboot || die "adb reboot fastboot failed"
wait_for_fastboot "$STAGE_FASTBOOT" || die "fastbootd never answered within ${STAGE_FASTBOOT}s after adb reboot fastboot"
milestone "$OUT" fastbootd-up
# Prove we are in userspace fastbootd and not the bootloader before flashing anything: a silent
# miss of the control block can otherwise look like a flash failure three steps later.
FB_DEVICES=$(timeout 20 fastboot -s "tcp:$FB_PORT" devices 2>&1 | head -3 | tr '\n' ' ')
FB_USERSPACE=$(timeout 20 fastboot -s "tcp:$FB_PORT" getvar is-userspace 2>&1 | grep -i 'is-userspace' | head -1 || true)
FB_PRODUCT=$(timeout 20 fastboot -s "tcp:$FB_PORT" getvar product 2>&1 | grep -i 'product' | head -1 || true)
milestone "$OUT" fastbootd-proof "devices=[$FB_DEVICES] ${FB_USERSPACE:-is-userspace: (no answer)} ${FB_PRODUCT:-product: (no answer)}"
case "$FB_USERSPACE" in
  *yes*) ;;
  *)
    milestone "$OUT" fastbootd-missing "is-userspace did not answer yes: ${FB_USERSPACE:-no answer}. Nothing was flashed."
    die "fastbootd-missing: is-userspace did not answer yes (${FB_USERSPACE:-no answer}), so this is not userspace fastbootd. Nothing was flashed and the lane ends here instead of grinding through commands that cannot answer."
    ;;
esac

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
# A vendor fstab that could not be patched is a named failure, not a boot. The image under test
# marks /data metadata-encrypted and cannot do that encryption on this vendor, so it formats
# /data, fails at `vdc cryptfs encryptFstab` with "Encryption failed", loses init_user0 and
# reboots into recovery at ~58s of guest time. Run 50871278620 spent twenty minutes producing
# exactly that because this path only warned and booted anyway.
#
# The route reasons are read back from the milestones the routes actually recorded -
# vendor-extract-failed from lib.sh's offline LP extract, vendor-pull-failed and
# vendor-fetch-failed from this script - so the FAIL cannot claim a route whose reason never
# reached the artifact.
vendor_fstab_unpatched() {
  local routes
  routes=$(grep -hoE 'vendor-(extract|pull|fetch)-failed' "$OUT/milestones.txt" 2>/dev/null | sort -u | paste -sd, -)
  milestone "$OUT" vendor-fstab-unpatched "no patched vendor image; the vendor fstab is unchanged; routes=${routes:-none-recorded}"
  die "HARNESS-VENDOR-FSTAB unpatched - the vendor image could not be obtained (${routes:-no route reason recorded in the milestones}); the image cannot encrypt and will die at ~58s"
}

if [ "${FSTAB_MODE:-patch}" = patch ]; then
  # super reads as zeros in the offline copy, so take vendor from fastbootd instead: fetch
  # the partition, edit the /data record of its fstab with debugfs, flash it back. Every
  # outcome is a milestone, including the exact error, because a silent fetch failure costs
  # a whole cycle.
  if [ ! -s "$OUT/vendor-patched.img" ]; then
    if [ -s "$OUT/vendor.img" ]; then
      milestone "$OUT" vendor-source "already have vendor from the base boot, $(stat -c %s "$OUT/vendor.img") bytes"
    else
      milestone "$OUT" vendor-fetch
      timeout 900 fastboot -s "tcp:$FB_PORT" fetch vendor "$OUT/vendor.img" >"$OUT/vendor-fetch.log" 2>&1 || true
    fi
    if [ -s "$OUT/vendor.img" ]; then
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
            # A pin that cannot be named is a boot that cannot happen: run 50983282755 spent 25
            # minutes restarting surfaceflinger, netd and the audio HAL because this stage could
            # fail with only a milestone and the pass went on to flash an image with no VNDK.
            # lib.sh's pin_vendor_vndk writes $OUT/vendor-vndk.state on every way out, so the
            # decision below is made on a recorded fact instead of on silence.
            VNDK_STATE=$(cat "$OUT/vendor-vndk.state" 2>/dev/null || echo "failed: no offline pin was recorded")
            case "${VNDK_VERSION:-}" in
              "") if [ "${VNDK_REQUIRE:-0}" = 1 ]; then
                    die "HARNESS-VNDK no pin: this lane requires a pin (VNDK_REQUIRE=1), VNDK_VERSION is unset, and the offline pin did not land (${VNDK_STATE}); the image would boot without a VNDK its vendor does not ship and die in linkerconfig"
                  fi
                  milestone "$OUT" vendor-vndk-none "no pin requested (VNDK_VERSION unset); offline pin state: ${VNDK_STATE}" ;;
              off) milestone "$OUT" vendor-vndk-off-declared "VNDK_VERSION=off: this lane declares it wants no pin; offline pin state: ${VNDK_STATE}" ;;
              *)  case "$VNDK_STATE" in
                    ok*) milestone "$OUT" vendor-vndk-pin-source "offline pin landed (${VNDK_STATE}); the in-image pin runs as well" ;;
                    *)   milestone "$OUT" vendor-vndk-pin-source "offline pin did not land (${VNDK_STATE}); the in-image pin is the only pin this lane has" ;;
                  esac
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
                      case "$VNDK_STATE" in
                        ok*) milestone "$OUT" vendor-vndk-in-image-failed "could not rewrite $VP; the offline pin landed (${VNDK_STATE}), so the image is pinned" ;;
                        *)   die "HARNESS-VNDK pin failed: could not rewrite $VP in the fetched vendor image and the offline pin did not land (${VNDK_STATE}); the image would boot unpinned" ;;
                      esac
                    fi
                  else
                    case "$VNDK_STATE" in
                      ok*) milestone "$OUT" vendor-vndk-no-prop "no build.prop or default.prop at the root of the fetched vendor image; the offline pin landed (${VNDK_STATE}), so the image is pinned" ;;
                      *)   die "HARNESS-VNDK pin failed: no build.prop or default.prop at the root of the fetched vendor image and the offline pin did not land (${VNDK_STATE}); the image would boot unpinned" ;;
                    esac
                  fi
            esac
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
    vendor_fstab_unpatched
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

case "${PERF_PROFILE:-off}" in
  off) : ;;
  timeout4|timeout4-display1024|timeout10|dexopt-verify)
    [ "$VARIANT" = control ] && [ "${USERDATA_MODE:-}" = erase ] && [ "${QMP_PROOF_TAP:-off}" = off ] \
      || die "performance profile requires control + erased userdata + no fixed-coordinate tap"
    # Preserve the pinned source; the flashed copy differs only by the properties under test
    # and ext4 metadata, and its hash is recorded so the copy is identifiable.
    PERF_IMG="$OUT/system-perf.img"
    cp --reflink=auto --sparse=always "$IMG" "$PERF_IMG"
    PERF_MNT=$(mktemp -d "$OUT/perf-system.XXXXXX")
    PERF_PROPS=()
    case "$PERF_PROFILE" in
      timeout4|timeout4-display1024) PERF_PROPS+=('ro.hw_timeout_multiplier=4') ;;
      timeout10) PERF_PROPS+=('ro.hw_timeout_multiplier=10') ;;
      dexopt-verify) PERF_PROPS+=('pm.dexopt.boot=verify' 'pm.dexopt.install=verify' 'pm.dexopt.bg-dexopt=verify') ;;
    esac
    if ! (
      sudo mount -o loop,rw,nosuid,nodev,noexec "$PERF_IMG" "$PERF_MNT" || exit 1
      trap 'sudo umount "$PERF_MNT"' EXIT
      sudo python3 ./set-perf-build-prop.py "$PERF_MNT/system/build.prop" "${PERF_PROPS[@]}" || exit 1
      for prop in "${PERF_PROPS[@]}"; do
        sudo grep -Fx "$prop" "$PERF_MNT/system/build.prop" || exit 1
      done
    ); then
      die "failed to write ${PERF_PROFILE} properties into the experiment copy"
    fi
    rmdir "$PERF_MNT" || die "experiment copy still mounted"
    milestone "$OUT" perf-profile "${PERF_PROFILE} props=${PERF_PROPS[*]} flashed_copy_sha256=$(sha256sum "$PERF_IMG" | cut -d' ' -f1)"
    IMG=$PERF_IMG
    ;;
  display1024)
    milestone "$OUT" perf-profile "display1024 (WindowManager size and density only; the image is the pinned source)"
    ;;
  *)
    die "unknown PERF_PROFILE '$PERF_PROFILE'"
    ;;
esac

# The multiplier in force, recorded once for the artifact and quoted by the digest, so a pass
# taken under a multiplied timeout can never be read later as a real-hardware pass. It is a lab
# setting for this VM only: it lives in the experiment copy's build.prop, never in the pinned
# source, never in a published image.
HW_MULT=1
case "${PERF_PROFILE:-off}" in
  timeout4|timeout4-display1024) HW_MULT=4 ;;
  timeout10) HW_MULT=10 ;;
esac
printf '%s\n' "$HW_MULT" > "$OUT/hw-timeout-multiplier.txt"
milestone "$OUT" hw-timeout-multiplier "value=$HW_MULT profile=${PERF_PROFILE:-off} set_in=build.prop of the flashed experiment copy lab_only=yes ships=no" 
# Re-proved immediately before the image is written: the host stream dying while the base VM ran
# must stop the attempt here, not after a flash.
./stream-gate.sh host "$OUT" 60 >/dev/null || die "$(./stream-gate.sh host "$OUT" 0) - stopped before flash"
milestone "$OUT" stream-gate-preflash "$(./stream-gate.sh state "$OUT")"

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
# The control block has to be gone before the image boots, or first-stage init reads
# boot-fastboot again and loops straight back into fastbootd instead of the flashed system.
# Erase it, then write a zeroed block and read the partition back through fastboot so the
# clear is a fact and not an assumption.
if fb erase misc >"$OUT/misc-erase.log" 2>&1; then
  fb flash misc "$OUT/zero-bcb.img" >>"$OUT/misc-erase.log" 2>&1 || true
  MISC_READBACK=$(fb getvar partition-type:misc 2>&1 | head -2 | tr '\n' ' ')
  milestone "$OUT" misc-bcb-cleared "erased and re-flashed a zeroed block; ${MISC_READBACK:-no readback}"
else
  fb flash misc "$OUT/zero-bcb.img" >"$OUT/misc-erase.log" 2>&1 \
    && milestone "$OUT" misc-bcb-cleared "erase refused; flashed a zeroed block instead" \
    || die "could not clear the boot-fastboot control block in misc: $(tail -2 "$OUT/misc-erase.log" | tr '\n' ' ')"
fi
milestone "$OUT" misc-cleared
stat -c %s "$OUT/serial.log" > "$OUT/image-serial-offset.txt"
fb reboot || die "fastboot reboot failed"
milestone "$OUT" rebooted-into-image
# A9's boot phase starts here. The guest's own uptime is zero by definition at kernel start and the
# reboot into the image is the last moment before it, so this is written directly rather than read:
# there is no guest clock to read yet, and the firmware's seconds are not in the guest's clock.
printf '0.0\tvm-start\n' >> "$OUT/phases.txt"
log "phase vm-start: guest uptime 0.0 by definition at kernel start (firmware time is not in the guest clock)"

# HARD GATE, guest side: the image is up and its own vendor is running our writer, so the guest
# stream must exist now. If it does not, nothing is captured and no test runs.
if ! GUEST_GATE=$(./stream-gate.sh guest "$OUT" 600); then
  printf '%s\n' "$GUEST_GATE" >> "$OUT/stream-gate.log"
  die "$GUEST_GATE - the image booted but its log stream is not live, so nothing was captured and no test ran"
fi
log "$GUEST_GATE"
nohup ./stream-gate.sh watch "$OUT" "$$" > "$OUT/stream-gate-watch.log" 2>&1 &
echo $! > "$OUT/stream-gate.pid"
milestone "$OUT" stream-gate-guest "$(./stream-gate.sh state "$OUT")"
# The guest's full logcat, on every run. It lands in guest-logcat.txt for the artifact, in the
# live feed beside the console, and in the incident digest; the Loki push is the only opt-in part.
nohup python3 ./loki-logcat.py "$OUT" "${GITHUB_RUN_ID:-local}" "$VARIANT" > "$OUT/guest-logcat-shipper.log" 2>&1 &
GUEST_LOGCAT_PID=$!
milestone "$OUT" guest-logcat-collector-started "job=rom-harness run_id=${GITHUB_RUN_ID:-local} variant=$VARIANT source=guest-logcat stage=image loki=${GUEST_LOGCAT_LOKI:-off}"

# The guest's root shell on hvc1 comes from the vendor side, so it exists whether or not
# zygote ever starts. Type into it in the background; it is a bonus channel, and the
# evidence that matters is written by the guest itself to ttyAMA0 (harness-win.sh).
if [ "${SCREEN:-off}" = on ]; then
  nohup bash -c 'source ./pins.env; source ./lib.sh; source ./vm.sh; console_probe "$1"' _ "$OUT" \
    > "$OUT/console-probe.log" 2>&1 &
  echo $! > "$OUT/console-probe.pid"
fi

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
# Both logcat routes run: the guest console path is the one that works when adbd is in Trade-In
# Mode and refuses a shell, and the direct ADB read is the one that works when the console path
# is what broke. Neither is a substitute for the other, and one failing must not silence the run.
nohup timeout "$((STAGE_IMAGE_BOOT + 120))" adb -s "${ADB_SERIAL:-127.0.0.1:5555}" logcat -b all -v threadtime > "$OUT/logcat-image.txt" 2>&1 &
LOGCAT_IMAGE_PID=$!
milestone "$OUT" image-adb-logcat-started "buffers=all format=threadtime serial=${ADB_SERIAL:-127.0.0.1:5555} parallel_with=guest-logcat"
export BOOT_NONCE="$RUN_NONCE"
if ! wait_for_boot "$OUT" "$STAGE_IMAGE_BOOT" image; then
  [ -z "$LOGCAT_IMAGE_PID" ] || kill "$LOGCAT_IMAGE_PID" 2>/dev/null || true
  timeout 60 adb -s "${ADB_SERIAL:-127.0.0.1:5555}" logcat -b all -d -v threadtime > "$OUT/logcat-image-tail.txt" 2>/dev/null || true
  extract_serial_evidence "$OUT"
  classify_image_boot "$OUT"
  die "the image under test did not reach boot_completed within ${STAGE_IMAGE_BOOT}s: $(cat "$OUT/image-boot-verdict.txt") (serial.log, serial-evidence.txt, logcat-image.txt, hvc-console.log and screens/ are uploaded)"
fi
phase_mark boot-completed
[ -z "$LOGCAT_IMAGE_PID" ] || kill "$LOGCAT_IMAGE_PID" 2>/dev/null || true

# live_publish runs inside the boot wait, so the feed stopped the moment boot_completed fired and
# the most interesting part of a pass, what happens after boot, was never live. Keep publishing
# from here on, in the background, until cleanup stops it.
(
  while [ ! -f "$OUT/live-state/stop-console-stream" ] && [ ! -f "$OUT/live-state/stop" ]; do
    live_publish "$OUT" || true
    sleep 15
  done
) &
LIVE_PUBLISH_PID=$!
echo "$LIVE_PUBLISH_PID" > "$OUT/live-publish.pid"
milestone "$OUT" live-publish-post-boot "publishing the console past boot_completed, pid $LIVE_PUBLISH_PID"

# One snapshot of the console as it stood at the moment the image boot was verified, and the
# counts that say what is in it. Every run so far has argued about which boot a serial.log line
# belonged to; this makes the image stage's own console impossible to mistake.
cp -f "$OUT/serial.log" "$OUT/serial-image-stage.log" 2>/dev/null || true
milestone "$OUT" serial-image "hw_timeout_multiplier=$HW_MULT $(./stream-gate.sh state "$OUT") bytes=$(stat -c %s "$OUT/serial.log" 2>/dev/null || echo 0) boots=$(grep -ac 'Booting Linux' "$OUT/serial.log" 2>/dev/null || echo 0) vendor-rc-parse=$(grep -ac 'Parsing file /vendor/etc/init/zz-harness-serial.rc' "$OUT/serial.log" 2>/dev/null || echo 0) harness-lines=$(grep -aic harness "$OUT/serial.log" 2>/dev/null || echo 0) win-lines=$(grep -ac 'HARNESS-WIN' "$OUT/serial.log" 2>/dev/null || echo 0) guest-t=$(grep -aoE '^\[ *[0-9]+\.[0-9]+\]' "$OUT/serial.log" 2>/dev/null | tail -1 | tr -d '[] ' || echo 0)"

# A9's settle, here rather than straight after the boot: the post-boot live publisher is running by
# now, so a settling lane is a lane with a live feed and a settle-progress milestone, not a silence
# a watcher has to guess at. The boot snapshot above is taken before the wait, so it stays what its
# name says - the console as it stood when the image boot was verified.
#
# The adb logcat capture is started for the boot wait and killed the moment boot_completed is
# marked, which leaves the rung above the console with a file that stopped growing before the
# settle began - and the settle is the one stage where the console goes quiet by design. Run
# 51033133420 landed on the console rung at 11:22:24Z for exactly that reason. Run a capture that
# lives as long as the settle and appends to the same file the rung already reads, so the middle
# rung is a live instrument rather than a snapshot of the boot.
SETTLE_LOGCAT_PID=""
if [ -n "${ADB_SERIAL:-}" ]; then
  nohup timeout "$(( SETTLE_S * SETTLE_HOST_FACTOR + SETTLE_GUARD_S + 120 ))" \
    adb -s "$ADB_SERIAL" logcat -b all -v threadtime >> "$OUT/logcat-image.txt" 2>&1 &
  SETTLE_LOGCAT_PID=$!
  milestone "$OUT" settle-logcat-capture "adb logcat capture kept alive for the settle, pid ${SETTLE_LOGCAT_PID}, appending to logcat-image.txt"
fi
settle_phase
[ -z "${SETTLE_LOGCAT_PID:-}" ] || kill "$SETTLE_LOGCAT_PID" 2>/dev/null || true

# The two markers the other side's route uses to say the image came up properly, plus the
# guest's own read of the control block, taken from inside the guest.
for k in 'odsign.key.done' 'odsign.verification.done'; do
  line=$(grep -a -- "$k" "$OUT/serial.log" 2>/dev/null | head -1 || true)
  if [ -n "$line" ]; then milestone "$OUT" "$k" "$(printf '%s' "$line" | cut -c1-180)"; else milestone "$OUT" "${k}-missing" "not in the serial log"; fi
done
MISC_LINE=$(grep -a 'HARNESS-MISC ' "$OUT/serial.log" 2>/dev/null | tail -1 || true)
[ -n "$MISC_LINE" ] && milestone "$OUT" misc-in-guest "$(printf '%s' "$MISC_LINE" | cut -c1-160)"

case "${PERF_PROFILE:-off}" in timeout4-display1024|display1024)
if [ "${QMP_INPUT:-off}" != off ]; then
  # First evidence is the actual QEMU framebuffer, ahead of waiting on the guest screencap.
  stamp=$(date -u +%Y%m%dT%H%M%SZ)
  if qmp_frame=$(/usr/bin/python3 ./qmp-display.py "$OUT" shot "image-boot-$stamp.ppm"); then
    mkdir -p "$OUT/screens"
    cp "$qmp_frame" "$OUT/screens/$(basename "$qmp_frame")"
    milestone "$OUT" perf-qmp-frame "screens/$(basename "$qmp_frame")"
  else
    milestone "$OUT" perf-qmp-frame-unavailable "local framebuffer capture failed; keep guest evidence separate"
  fi
fi
;;
esac

# The boot animation's own switch decides whether a frame can be evidence at all. Record what the
# guest said about it, verbatim, next to the capture verdict.
for marker in HARNESS-WIN-BOOTANIM-DONE HARNESS-WIN-BOOTANIM-STUCK HARNESS-WIN-WINDOW HARNESS-WIN-ACTIVITY; do
  line=$(grep -a "$marker" "$OUT/serial.log" 2>/dev/null | tail -1 || true)
  [ -n "$line" ] && milestone "$OUT" "bootanim-$(printf '%s' "$marker" | sed 's/HARNESS-WIN-//' | tr 'A-Z' 'a-z')" "$(printf '%s' "$line" | cut -c1-400)"
done

# A live session keeps this runner and this guest up for further commands instead of ending the
# job and dispatching a new lane. The controller writes control/<run>.cmd on the run branch.
if [ "${LIVE_MINUTES:-0}" -gt 0 ] 2>/dev/null; then
  LIVE_DEADLINE=$(( $(date +%s) + LIVE_MINUTES * 60 ))
  milestone "$OUT" live-session-started "minutes=$LIVE_MINUTES deadline=$LIVE_DEADLINE branch=run-logs/${GITHUB_RUN_ID:-local}"
  bash ./live-session.sh "$OUT" "$LIVE_DEADLINE" || log "live session exited non-zero"
  milestone "$OUT" live-session-ended
fi

CAPTURE_RC=0
if [ "${WINCAP:-on}" = on ]; then
  # The capture check runs in a subshell so the ADB diagnostics still run if the PNG fails.
  (verify_win_capture "$OUT") || CAPTURE_RC=$?
else
  milestone "$OUT" win-png-skipped "capture is off"
fi

# Written here as well as from the exit path, so a lane that finishes its capture carries the
# evidence in the same shape as a lane that dies: win_evidence is idempotent and reads $OUT.
win_evidence "$OUT"

# What init said about our own services, and why an exec failed when it did. init prints
# `failed (2)` for ENOENT on the binary and `failed (13)` for EACCES, so the next run names the
# cause instead of us guessing at it.
# pipefail makes this pipeline return grep's 1 when there is nothing to report, and set -e then
# ends the pass with no message: this is the line that killed 50668199570 0.4s after win-png-host,
# with every capture check passed. The absence of a match is the good case here, so say so.
SVC_SIG=$(grep -aE "harness-(win|probe|ident).*(failed \([0-9]+\)|not found|Permission denied)|init: (cannot execve|Skipping)" "$OUT/serial.log" 2>/dev/null | head -5 | tr '\n' '|' | cut -c1-400 || true)
milestone "$OUT" harness-exec "$( [ -n "$SVC_SIG" ] && printf '%s' "$SVC_SIG" || echo 'no exec failure naming a harness service' )"
grep -aE 'HARNESS-(SCRIPT|PROBE|BOOT-IDENT|MISC)' "$OUT/serial.log" 2>/dev/null | head -8 > "$OUT/harness-console-markers.txt" || true
[ -s "$OUT/harness-console-markers.txt" ] && milestone "$OUT" harness-markers "$(tr '\n' '|' < "$OUT/harness-console-markers.txt" | cut -c1-400)"

# The console only carries a 64-byte stub now, so there is nothing to decode: the picture has to
# arrive over the 9p share, and verify_win_capture is what decides whether it did.
if grep -qa '===WINPNG-STUB' "$OUT/serial.log" 2>/dev/null; then
  milestone "$OUT" win-stub "the guest reported a PNG over the console; the file itself must be in hostshare"
fi

# Live control, started the moment the image answers: a tokenised page that shows the guest's
# hvc1 console and writes what is typed into the fifo console-tap already forwards. adb is not
# coming back in this phase, so this is the control channel. The URL goes into the serial log
# itself so it reaches the live-published log, not just the job log.
if [ "${LIVE_CONTROL:-off}" = on ] && [ "${GUEST_LOGCAT_LOKI:-off}" != on ]; then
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
if [ "${QMP_PROOF_TAP:-off}" != off ]; then
  if [ "${QMP_INPUT:-off}" = off ]; then
    die "qmp_proof_tap requires local QMP input"
  fi
  if /usr/bin/python3 ./qmp-proof.py "$OUT" "$QMP_PROOF_TAP"; then
    milestone "$OUT" qmp-proof-observed "navigation candidate; verify the timestamped frames"
  else
    milestone "$OUT" qmp-proof-unverified "see the frame index; no verified tap result"
  fi
fi
if read_image_adb_props "$OUT"; then
  milestone "$OUT" image-adb-props "read via adb serial=$ADB_SERIAL"
else
  milestone "$OUT" image-adb-props-unavailable "no complete getprop snapshot; see adb-image-transport.log"
fi
DEV_FINGERPRINT=$(grep -m1 '^\[ro\.system\.build\.fingerprint\]' "$OUT/device-props.txt" | sed 's/.*: \[\(.*\)\]/\1/' || true)
DEV_RELEASE=$(sed -n 's/^\[ro\.build\.version\.release\]: \[\(.*\)\]$/\1/p' "$OUT/device-props.txt" | head -1 || true)
# The guest prints its own identity to the console because adb is refused in Trade-In Mode. That
# marker, not adb, is the source of the value the gate compares, so a lane is not failed for a
# transport the image never offers.
IMAGE_PROPS_LINE=$(grep -a 'HARNESS-IMAGE-PROPS ' "$OUT/serial.log" 2>/dev/null | tail -1 || true)
if [ -n "$IMAGE_PROPS_LINE" ]; then
  GUEST_FINGERPRINT=$(printf '%s' "$IMAGE_PROPS_LINE" | sed -n 's/.*fingerprint=\([^ ]*\).*/\1/p')
  GUEST_RELEASE=$(printf '%s' "$IMAGE_PROPS_LINE" | sed -n 's/.* release=\([^ ]*\).*/\1/p')
  GUEST_BUILDPROP_SHA=$(printf '%s' "$IMAGE_PROPS_LINE" | sed -n 's/.*buildprop_sha256=\([^ ]*\).*/\1/p')
  milestone "$OUT" image-props-guest "fingerprint=$GUEST_FINGERPRINT release=$GUEST_RELEASE buildprop_sha256=$GUEST_BUILDPROP_SHA"
  [ -z "$DEV_FINGERPRINT" ] && DEV_FINGERPRINT=$GUEST_FINGERPRINT
  [ -z "$DEV_RELEASE" ] && DEV_RELEASE=$GUEST_RELEASE
  HOST_BUILDPROP_SHA=$(sha256sum "$OUT/image-build.prop" 2>/dev/null | cut -d' ' -f1 || true)
  if [ -n "$HOST_BUILDPROP_SHA" ] && [ -n "$GUEST_BUILDPROP_SHA" ] && [ "$GUEST_BUILDPROP_SHA" != unreadable ]; then
    if [ "$GUEST_BUILDPROP_SHA" = "$HOST_BUILDPROP_SHA" ]; then
      milestone "$OUT" image-props-buildprop "guest /system/build.prop sha256 matches the flashed copy: $HOST_BUILDPROP_SHA"
    else
      milestone "$OUT" image-props-buildprop-mismatch "guest $GUEST_BUILDPROP_SHA != flashed $HOST_BUILDPROP_SHA"
    fi
  fi
else
  milestone "$OUT" image-props-guest-missing "no HARNESS-IMAGE-PROPS marker in serial.log; falling back to adb values"
fi
log "device says: release=$DEV_RELEASE fingerprint=$DEV_FINGERPRINT"
# This image never starts adbd, so a booted system is often silent on adb. The boot was already
# verified from the serial console, and the guest took its own screenshot; a dead adb is a fact
# to record, not a reason to fail a run that booted.
if [ -z "$DEV_RELEASE" ]; then
  log "no image release read over adb; boot evidence=serial, fingerprint check still required"
  echo "adb-unavailable-in-image" > "$OUT/adb-image.txt"
else
  echo "adb-ok release=$DEV_RELEASE" > "$OUT/adb-image.txt"
  [ "$DEV_RELEASE" = "$GSI_ANDROID_RELEASE" ] || die "device release $DEV_RELEASE != image release $IMAGE_RELEASE"
fi
# What the gate compares, and why it is not the fingerprint string: this VM's vendor build sets
# ro.build.fingerprint to the virtio device build, so the guest reports
# VirtIO/lineage_virtio_arm64only/... while the flashed GSI's own build.prop says
# google/lineage_arm64_bvN4/generic_arm64/... Comparing those two strings can never match, with
# or without adb, and that is what failed every lane tonight. The guest's /system/build.prop
# sha256 is the fact that answers the question: it is the file the pass read out of the image it
# flashed, byte for byte.
GUEST_GATE_OK=no
if [ -n "${GUEST_BUILDPROP_SHA:-}" ] && [ "$GUEST_BUILDPROP_SHA" != unreadable ] && [ -n "${HOST_BUILDPROP_SHA:-}" ]; then
  if [ "$GUEST_BUILDPROP_SHA" = "$HOST_BUILDPROP_SHA" ]; then
    GUEST_GATE_OK=yes
    milestone "$OUT" image-identity "running /system/build.prop matches the flashed copy sha256=$HOST_BUILDPROP_SHA; guest fingerprint=$GUEST_FINGERPRINT (vendor build sets ro.build.fingerprint)"
  else
    die "the running system is not the image under test (guest /system/build.prop $GUEST_BUILDPROP_SHA != flashed $HOST_BUILDPROP_SHA; guest fingerprint $GUEST_FINGERPRINT, image fingerprint $IMAGE_FINGERPRINT)"
  fi
elif [ -n "$IMAGE_FINGERPRINT" ] && [ "$DEV_FINGERPRINT" != "$IMAGE_FINGERPRINT" ]; then
  die "the running system is not the image under test (device $DEV_FINGERPRINT != image $IMAGE_FINGERPRINT, and no guest build.prop hash to compare)"
fi

# The capture is only evidence if the guest log covering it is complete.
./stream-gate.sh guest "$OUT" 30 >/dev/null || die "$(./stream-gate.sh guest "$OUT" 0) - the capture cannot be claimed on a partial guest log"
milestone "$OUT" stream-gate-precapture "$(./stream-gate.sh state "$OUT")"

# What the host side says about adb, in the forms that settle a transport argument: the device
# list, the device state, and the guest's own adbd service and port through a shell.
if command -v adb >/dev/null 2>&1; then
  {
    # When the probe cannot print, the question is whether the key or the transport is at fault.
    # These three lines separate them: the client version, whether the host is listening on the
    # forwarded port at all, and whether QEMU was even told to forward it.
    echo "== adb version"
    timeout 20 adb version 2>&1 | head -2 || true
    echo "== host listener on 5555"
    { ss -ltnp 2>/dev/null || netstat -ltn 2>/dev/null; } | grep -E '5555' || echo "no host listener on 5555"
    echo "== qemu hostfwd"
    grep -o 'hostfwd=tcp:127.0.0.1:5555-:5555' "$OUT/qemu-cmdline.txt" 2>/dev/null || echo "no 5555 hostfwd in qemu-cmdline.txt"
    echo "== adb devices -l"
    timeout 20 adb devices -l 2>&1 || true
    echo "== adb -s ${ADB_SERIAL:-127.0.0.1:5555} get-state"
    timeout 20 adb -s "${ADB_SERIAL:-127.0.0.1:5555}" get-state 2>&1 || true
    echo "== adb connect 127.0.0.1:5555"
    timeout 20 adb connect 127.0.0.1:5555 2>&1 || true
    echo "== adb devices -l (after connect)"
    timeout 20 adb devices -l 2>&1 || true
    echo "== adb -s ${ADB_SERIAL:-127.0.0.1:5555} shell getprop"
    timeout 20 adb -s "${ADB_SERIAL:-127.0.0.1:5555}" shell 'getprop init.svc.adbd; getprop service.adb.tcp.port; getprop ro.adb.secure' 2>&1 || true
    echo "== adb -s ${ADB_SERIAL:-127.0.0.1:5555} shell echo ADB-SHELL-OK && getprop ro.build.version.release"
    timeout 20 adb -s "${ADB_SERIAL:-127.0.0.1:5555}" shell 'echo ADB-SHELL-OK; getprop ro.build.version.release; id' 2>&1 || true
  } > "$OUT/adb-transport-probe.txt" 2>&1
  milestone "$OUT" adb-transport-probe "$(tr '\n' ' ' < "$OUT/adb-transport-probe.txt" | cut -c1-300)"
fi

[ "$CAPTURE_RC" -eq 0 ] || die "Settings capture did not pass; see win-png milestones"

if [ -z "${TEST_APK_URL:-}" ]; then
  log "pass $VARIANT: image booted, guest evidence captured; no test APK configured, so the app-test stage is skipped hw_timeout_multiplier=$HW_MULT $(./stream-gate.sh state "$OUT")"
  exit 0
fi
if [ ! -s "$OUT/adb-image.txt" ] || ! grep -q '^adb-ok' "$OUT/adb-image.txt"; then
  log "pass $VARIANT: image booted, guest evidence captured, app tests skipped (no adbd in this image) hw_timeout_multiplier=$HW_MULT $(./stream-gate.sh state "$OUT")"
  exit 0
fi

log "capturing logcat for the whole test pass"
adb_ logcat -b all -v threadtime > "$OUT/logcat.txt" 2>&1 &
LOGCAT_PID=$!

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
adb_ shell 'logcat -b all -d' > "$OUT/logcat-full.txt" 2>/dev/null || true

log "pass $VARIANT finished, tests exit $TESTS_RC hw_timeout_multiplier=$HW_MULT $(./stream-gate.sh state "$OUT")"
[ -f "$OUT/results.json" ] || die "tests.py produced no results"
exit $TESTS_RC
