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

pkill -f "gsi[-]guest-proof" 2>/dev/null || true
[ "${FAILED:-0}" = 1 ] && exit 1
exit 0
