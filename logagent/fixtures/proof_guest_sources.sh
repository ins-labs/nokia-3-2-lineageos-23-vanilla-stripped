#!/bin/sh
# The three guest sources, proved with the real guest script and the real console loop.
#
# The guest script (scripts/harness-vendor/harness-guest-sources.sh) is written for
# /system/bin/sh with logcat, dmesg and getprop in the image.  Every path it uses is an
# environment override, so it runs here against stubs that behave like those binaries, and
# what it emits on "the console" is a file - exactly the file the host's console loop tails.
#
#   1. all three ready: the guest's own GUEST-READY lines become <src>.feed.ready for logcat,
#      dmesg (after_boot=yes) and tombstone-anr (looked_at=...), and the feeds carry the lines;
#   2. dmesg is not ready on boot-time kernel lines: a console that carries kernel output but
#      no post-boot GUEST-READY leaves dmesg.feed full and dmesg.feed.ready absent, and the
#      lane stops on it;
#   3. the tombstone poller beats when it finds nothing, naming the paths it looked at.
set -u
HERE=$(cd "$(dirname "$0")/.." && pwd)          # logagent/
REPO=$(cd "$HERE/.." && pwd)
W=${WORK:-/tmp/gsi-guest-proof}
GUEST="$REPO/scripts/harness-vendor/harness-guest-sources.sh"

pkill -f "gsi[-]guest-proof" 2>/dev/null || true
sleep 0.3
rm -rf "$W"; mkdir -p "$W/bin" "$W/tomb1" "$W/tomb2"
# the switch scripts/lib.sh writes into the vendor image when the log agent is on
SWITCH="$W/harness-guest-sources.on"; printf 'on\n' > "$SWITCH"

# stubs that behave like the guest's binaries
cat > "$W/bin/logcat" <<'STUB'
#!/bin/sh
echo "I/ActivityManager: stub logcat line"
STUB
cat > "$W/bin/dmesg" <<'STUB'
#!/bin/sh
# -w: follow; the proof only needs a couple of post-boot lines
echo "[  900.000001] stub dmesg line after boot"
echo "[  901.000002] stub dmesg line after boot"
STUB
cat > "$W/bin/getprop" <<'STUB'
#!/bin/sh
# boot_completed reads 1 only when the proof says the guest has booted
if [ -f "$HARNESS_BOOT_FLAG" ]; then echo 1; else echo 0; fi
STUB
chmod +x "$W/bin/"*

run_guest() { # console booted(0|1) tag
  console=$1; booted=$2; tag=$3
  dir="$W/$tag"; mkdir -p "$dir"
  [ "$booted" = 1 ] && : > "$dir/booted" || rm -f "$dir/booted"
  : > "$console"
  HARNESS_CONSOLE="$console" HARNESS_LOGCAT="$W/bin/logcat" HARNESS_DMESG="$W/bin/dmesg" \
  HARNESS_GUEST_SOURCES_SWITCH="$SWITCH" HARNESS_BOOT_WAIT_S="${BOOT_WAIT_S:-720}" \
  HARNESS_BOOTPROP="$W/bin/getprop" HARNESS_BOOT_FLAG="$dir/booted" \
  HARNESS_TOMBSTONE_DIRS="$W/tomb1,$W/tomb2" HARNESS_POLL_S=1 \
      sh "$GUEST" > "$dir/guest.out" 2>&1 &
  echo $!
}

run_loop() { # console captures tag
  console=$1; cap=$2; tag=$3
  mkdir -p "$cap"
  timeout 20 python3 "$HERE/bin/guestfeed.py" --console "$console" --out "$cap" \
      --ready-wait 6 > "$W/$tag.feed.out" 2>&1
  echo "  console-loop exit=$?"
}

echo "=== 1. the guest emits, the loop routes, the readiness records appear"
C1="$W/console-1.log"
G1=$(run_guest "$C1" 1 ready)
sleep 4
echo "  guest lines on the console: $(wc -l < "$C1")"
grep "GUEST-READY" "$C1" | sed 's/^/    /' | head -5
run_loop "$C1" "$W/cap1" ready
for s in logcat dmesg tombstone-anr; do
  printf '  %-14s feed=%s lines=%s ready=%s\n' "$s" \
    "$([ -f "$W/cap1/$s.feed" ] && echo yes || echo no)" \
    "$(wc -l < "$W/cap1/$s.feed" 2>/dev/null || echo 0)" \
    "$(cat "$W/cap1/$s.feed.ready" 2>/dev/null | cut -c1-120 || echo none)"
done
kill "$G1" 2>/dev/null

echo "=== 1b. the same markers behind the kernel's prefix, as a real console carries them"
# The console is a kernel console: every guest line arrives behind the kernel's own stamp and task
# id, e.g. `[  826.296488][ T5323] HARNESS-GUEST-SRC dmesg GUEST-READY src=dmesg ...`. Run
# 51094857594 carried 3,709,000 bytes of dmesg lines in that form and recorded no dmesg.feed.ready
# at all, because the loop looked for the marker at column 0. Both forms have to record a
# readiness, so this case fails if the prefix is ever unhandled again.
C1B="$W/console-1b.log"; : > "$C1B"
for _s in logcat dmesg tombstone-anr; do
  printf '[  826.296488][ T5323] HARNESS-GUEST-SRC %s GUEST-READY src=%s transport=console after_boot=yes\n' "$_s" "$_s" >> "$C1B"
done
printf '[  826.400001][ T5323] HARNESS-GUEST-SRC tombstone-anr TOMBSTONE-LOOK looked_at=/data/tombstones found=0\n' >> "$C1B"
run_loop "$C1B" "$W/cap1b" prefixed
pref_ready=0
for s in logcat dmesg tombstone-anr; do
  [ -f "$W/cap1b/$s.feed.ready" ] && pref_ready=$((pref_ready + 1))
done
pref_lines=$(wc -l < "$W/cap1b/dmesg.feed" 2>/dev/null || echo 0)
if [ "$pref_ready" -eq 3 ] && [ "${pref_lines:-0}" -ge 1 ]; then
  echo "  CASE OK: all three readiness records written from kernel-prefixed lines (dmesg.feed lines=$pref_lines)"
else
  echo "  CASE FAIL: $pref_ready of 3 readiness records written from kernel-prefixed lines (dmesg.feed lines=$pref_lines)"
  FAILED=1
fi

echo "=== 2. boot-time kernel lines are not dmesg readiness"
C2="$W/console-2.log"
: > "$C2"
# what the console carries during boot: kernel lines, no guest record at all
printf '[    0.000000] Booting Linux on physical CPU 0x0\n[    1.204001] kernel: binder: 1:1 transaction ok\n' >> "$C2"
run_loop "$C2" "$W/cap2" preboot
printf '  dmesg.feed lines=%s ready=%s\n' \
  "$(wc -l < "$W/cap2/dmesg.feed" 2>/dev/null || echo 0)" \
  "$([ -f "$W/cap2/dmesg.feed.ready" ] && echo yes || echo NO)"

echo "=== 3. the tombstone poller beats when it finds nothing"
grep "TOMBSTONE-LOOK" "$C1" | head -3 | sed 's/^/    /'
printf '  beats: %s, all naming the paths: %s\n' \
  "$(grep -c 'TOMBSTONE-LOOK' "$C1")" \
  "$(grep 'TOMBSTONE-LOOK' "$C1" | grep -c 'looked_at=' )"

echo "=== 4. a console that does not exist yet is waited for, not failed on"
# This is the shape of a real lane: the log agent starts before the pass, so serial.log does not
# exist when the loop starts. Run 51068963007 stopped on exactly that, instantly, before its
# first pass ran a second.
C4="$W/console-4.log"; rm -f "$C4"; mkdir -p "$W/cap4"
( timeout 40 python3 "$HERE/bin/guestfeed.py" --console "$C4" --out "$W/cap4" \
    --ready-wait 20 --poll 0.2 > "$W/cap4.out" 2>&1 ) &
LOOP=$!
sleep 3
: > "$C4"
for _s in logcat dmesg tombstone-anr; do
  printf 'HARNESS-GUEST-SRC %s GUEST-READY src=%s transport=console after_boot=yes\n' "$_s" "$_s" >> "$C4"
done
printf '[    1.000000] kernel: binder: 1:1 transaction ok\n' >> "$C4"
wait $LOOP; rc=$?
waits=$(grep -c 'GUEST-FEED-WAIT' "$W/cap4.out" 2>/dev/null); [ -n "$waits" ] || waits=0
ready=$(grep -c 'GUEST-FEED-READY' "$W/cap4.out" 2>/dev/null); [ -n "$ready" ] || ready=0
grep 'GUEST-FEED-WAIT\|GUEST-FEED-READY\|GUEST-FEED-FAIL' "$W/cap4.out" | cut -c1-120 | sed 's/^/    /'
if [ "$waits" -ge 1 ] && [ "$ready" -ge 1 ] && [ "$rc" -eq 0 ]; then
  echo "  CASE OK: the loop waited ($waits wait line(s)) and then became ready"
else
  echo "  CASE FAIL: wait lines=$waits ready lines=$ready exit=$rc"
  FAILED=1
fi

echo "=== 5. the lane stops when a guest source never reports ready"
cd "$HERE" && timeout 40 sh fixtures/proof_lane.sh guest-absent 2>&1 | grep -E "^(GUEST-FEED|LANE-STOP)" | cut -c1-140 | sed 's/^/  /'

echo "=== 6. no switch, no output, exit 0: with the log agent off nothing changes in the guest"
C6="$W/console-6.log"; : > "$C6"
HARNESS_CONSOLE="$C6" HARNESS_GUEST_SOURCES_SWITCH="$W/no-such-switch.on" HARNESS_BOOT_WAIT_S=2 \
    sh "$GUEST" > "$W/case6.out" 2>&1; rc6=$?
lines6=$(wc -l < "$C6")
if [ "$rc6" -eq 0 ] && [ "$lines6" -eq 0 ]; then
  echo "  CASE OK: silent, exit 0, console untouched"
else
  echo "  CASE FAIL: exit=$rc6 console_lines=$lines6"; FAILED=1
fi

echo "=== 7. no boot_completed: dmesg is NOT ready, the wait is bounded, and the loop names it"
C7="$W/console-7.log"; : > "$C7"; mkdir -p "$W/cap7"
BOOT_WAIT_S=2 G7=$(BOOT_WAIT_S=2 run_guest "$C7" 0 noboot)
sleep 6
grep "GUEST-NOT-READY src=dmesg\|TOMBSTONE-LOOK" "$C7" | head -3 | cut -c1-170 | sed 's/^/    /'
( timeout 12 python3 "$HERE/bin/guestfeed.py" --console "$C7" --out "$W/cap7" --ready-wait 4 \
    > "$W/cap7.out" 2>&1 ) || true
grep "GUEST-FEED-PARTIAL\|GUEST-FEED-READY\|GUEST-FEED-ABSENT" "$W/cap7.out" | cut -c1-190 | sed 's/^/    /'
if grep -q 'GUEST-FEED-PARTIAL' "$W/cap7.out" && grep -q 'missing=dmesg' "$W/cap7.out" \
   && grep -q 'never read 1 in 2s' "$C7"; then
  echo "  CASE OK: a guest that never booted leaves dmesg named missing, and the lane is told"
else
  echo "  CASE FAIL: no partial naming dmesg, or no bounded wait in the record"; FAILED=1
fi
kill "$G7" 2>/dev/null

pkill -f "gsi[-]guest-proof" 2>/dev/null || true
[ "${FAILED:-0}" = 1 ] && exit 1
exit 0
