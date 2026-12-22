#!/system/bin/sh
# The three guest sources of §15.1, emitted on the console: logcat, dmesg, tombstone-anr.
#
# This image has no adbd, so all three come off the console.  Each one says when it is
# ready, in its own line, and the line says which side of the boot the proof sits on:
#
#   HARNESS-GUEST-SRC <src> GUEST-READY src=<src> transport=console after_boot=<yes|no> ...
#
# Two of the three can lie by being quiet, and the lines are shaped to stop that:
#
#   * dmesg is NOT ready because the console already carried kernel lines during boot.  It is
#     ready only after sys.boot_completed, and the record says after_boot=yes with the marker
#     it waited for, so a reader can see the proof is post-boot and not a boot-time echo.
#   * the tombstone poller beats every HARNESS_POLL_S whether or not it finds anything, naming
#     the paths it looked at.  "Quiet" is then a recorded observation, not an absence that a
#     broken poller can hide behind.
#
# logcat is left to harness-live-logcat.sh, which already restarts its loop and says when it
# did; this script only records that it is up.  It does not judge whether logcat is advancing:
# that is the verifier's NOT-ADVANCING check, and a second judge here would be a second opinion
# on one fact.
#
# Every path is overridable so the loop can be run on a host against stubs (tests/stream-switch
# and logagent/fixtures/proof_guest_sources.sh do exactly that).
set -u
# The switch is written into the vendor image by scripts/lib.sh only when the log agent is on, so
# that with the log agent off nothing changes in the guest. The service in zz-harness-serial.rc
# starts unconditionally (init cannot test a file), and this is where the switch is honoured: no
# switch, no output, exit 0, silently. HARNESS_GUEST_SOURCES_SWITCH lets a host proof drive both
# states without a guest.
SWITCH=${HARNESS_GUEST_SOURCES_SWITCH:-/vendor/etc/harness-guest-sources.on}
if [ ! -e "$SWITCH" ]; then
  exit 0
fi
# The target, and why it is /dev/kmsg: every other harness script reaches the lane's console
# through init's stdio_to_kmsg, and the lane's serial-hvc1 source tails serial.log. This script
# used to open /dev/hvc1 directly, which is a different virtconsole - run 51073649246 showed the
# service parsed, started and emitted for 25 minutes into a stream nothing read, while the lane's
# console carried zero HARNESS-GUEST-SRC lines. /dev/kmsg is the same path the other scripts use.
# HARNESS_CONSOLE overrides it for a host proof; every line names the target it used, so a missing
# source can be told apart from a wrong one.
CONSOLE=${HARNESS_CONSOLE:-/dev/kmsg}
LOGCAT=${HARNESS_LOGCAT:-/system/bin/logcat}
DMESG=${HARNESS_DMESG:-/system/bin/dmesg}
GETPROP=${HARNESS_BOOTPROP:-/system/bin/getprop}
TOMB_DIRS=${HARNESS_TOMBSTONE_DIRS:-/data/tombstones,/data/anr}
POLL=${HARNESS_POLL_S:-5}
BOOT_MARKER=${HARNESS_BOOT_MARKER:-sys.boot_completed}

say() { printf 'HARNESS-GUEST-SRC %s console=%s\n' "$*" "$CONSOLE" >> "$CONSOLE"; }
stamp() { date -u '+%Y-%m-%dT%H:%M:%SZ'; }

# --- logcat: the existing loop is the emitter; this records that it is up ---
if [ -x "$LOGCAT" ] || command -v "$LOGCAT" >/dev/null 2>&1; then
  say "logcat GUEST-READY src=logcat transport=console after_boot=no utc=$(stamp) " \
      "emitter=harness-live-logcat.sh note=\"the guest's own loop restarts it and says when it did\""
else
  say "logcat GUEST-NOT-READY src=logcat transport=console reason=\"no logcat binary at $LOGCAT\""
fi

# --- dmesg: only after the guest says it has booted ---
# The wait is bounded and the bound is named in the record: a lane that never reaches
# sys.boot_completed must not leave this loop holding the lane's guest-feed gate open past the
# lane's own stages. 720 s by default, inside the lane's 1800 s guest gate, overridable so a host
# proof does not wait it out.
BOOT_WAIT_S=${HARNESS_BOOT_WAIT_S:-720}
i=0
while [ "$i" -lt "$BOOT_WAIT_S" ]; do
  booted=$("$GETPROP" "$BOOT_MARKER" 2>/dev/null | tr -d '[:space:]')
  [ "$booted" = "1" ] && break
  i=$((i + 2))
  sleep 2
done
if [ "$booted" = "1" ]; then
  if [ -x "$DMESG" ] || command -v "$DMESG" >/dev/null 2>&1; then
    say "dmesg GUEST-READY src=dmesg transport=console after_boot=yes boot_marker=$BOOT_MARKER " \
        "utc=$(stamp) note=\"post-boot only: boot-time kernel console lines are not this proof\""
    ( "$DMESG" -w 2>/dev/null || "$DMESG" -w 2>&1 ) | while IFS= read -r line; do
      printf 'HARNESS-GUEST-SRC dmesg DMESG %s\n' "$line" >> "$CONSOLE"
    done &
  else
    say "dmesg GUEST-NOT-READY src=dmesg transport=console reason=\"no dmesg binary at $DMESG\""
  fi
else
  say "dmesg GUEST-NOT-READY src=dmesg transport=console " \
      "reason=\"$BOOT_MARKER never read 1 in ${i}s; a pre-boot kernel line is not readiness\" " \
      "waited_s=$i"
fi

# --- tombstone-anr: a poller that beats whether or not it finds anything ---
first=1
while :; do
  found=0
  for d in $(printf '%s' "$TOMB_DIRS" | tr ',' ' '); do
    n=$(ls -1 "$d" 2>/dev/null | wc -l | tr -d ' ')
    found=$((found + ${n:-0}))
  done
  say "tombstone-anr TOMBSTONE-LOOK looked_at=$TOMB_DIRS found=$found utc=$(stamp)"
  if [ "$first" = 1 ]; then
    say "tombstone-anr GUEST-READY src=tombstone-anr transport=console after_boot=yes " \
        "utc=$(stamp) looked_at=$TOMB_DIRS found=$found " \
        "note=\"the poller beats when it finds nothing, so quiet is an observation\""
    first=0
  fi
  sleep "$POLL"
done
