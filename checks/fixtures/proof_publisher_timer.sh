#!/usr/bin/env bash
# checks/fixtures/proof_publisher_timer.sh - make CHK-PUBLISHER-OWN-TIMER fail on purpose.
#
# C19 is the row that is easiest to record and hardest to prove, because the failure it names is
# invisible in a green lane: a publisher driven from inside the boot waits publishes right up to
# the flash, nothing across it, and everything afterwards in one burst. Every scenario here is a
# synthetic lane - a live-push.log and a milestones.txt this script writes - so the check is
# decided on the series shape alone, with no runner and no QEMU.
#
#   usage: checks/fixtures/proof_publisher_timer.sh
#   exit:  0 when every scenario behaved, 1 when one did not
set -uo pipefail

here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
capture="$repo/checks/capture_publish_series.sh"
check="$repo/checks/check_publisher_timer.py"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

fails=0
total=0

report() {  # report <name> <expected exit> <actual exit>
  total=$((total + 1))
  if [ "$2" -eq "$3" ]; then
    echo "    exit: $3 (expected $2)  PASS"
  else
    echo "    exit: $3 (expected $2)  FAIL"
    fails=$((fails + 1))
  fi
}

assert_named() {  # assert_named <file> <pattern> <what>
  total=$((total + 1))
  if grep -q "$2" "$1"; then
    echo "    $3  PASS"
  else
    echo "    $3  FAIL"
    fails=$((fails + 1))
  fi
}

# A lane whose publisher runs every 30 s from 10:00:00Z to 10:09:00Z, with the flash at 10:03:00Z
# and the image boot at 10:03:10Z - the shape a lane actually has.
lane() {  # lane <dir> [skip-from] [skip-to]  (seconds into the lane)
  local dir=$1 from=${2:-} to=${3:-}
  mkdir -p "$dir"
  : > "$dir/live-push.log"
  : > "$dir/milestones.txt"
  local t=0 stamp base
  base=$(date -u -d '2026-12-22T10:00:00Z' +%s)
  while [ "$t" -le 540 ]; do
    if [ -z "$from" ] || [ "$t" -lt "$from" ] || [ "$t" -gt "$to" ]; then
      stamp=$(date -u -d "@$(( base + t ))" '+%Y-%m-%dT%H:%M:%SZ')
      printf '%s pushed console=%d logcat=0 host=0 bytes\n' "$stamp" "$(( 100 + t ))" \
        >> "$dir/live-push.log"
    fi
    t=$((t + 15))
  done
  printf '%s flash-start\n' "$(date -u -d "@$(( base + 180 ))" '+%Y-%m-%dT%H:%M:%SZ')" \
    >> "$dir/milestones.txt"
  printf '%s flashed_image\n' "$(date -u -d "@$(( base + 190 ))" '+%Y-%m-%dT%H:%M:%SZ')" \
    >> "$dir/milestones.txt"
  printf '%s image-boot-start\n' "$(date -u -d "@$(( base + 200 ))" '+%Y-%m-%dT%H:%M:%SZ')" \
    >> "$dir/milestones.txt"
}

run() {  # run <name> <expected exit> <dir>
  local name=$1 expected=$2 dir=$3
  echo "### $name"
  "$capture" "$dir" > "$work/$name.series" 2>&1
  python3 "$check" "$work/$name.series" > "$work/$name.out" 2>&1
  local rc=$?
  sed 's/^/    /' "$work/$name.out"
  report "$name" "$expected" "$rc"
  echo
}

# 1. the healthy lane: nothing to find
lane "$work/healthy"
run healthy 0 "$work/healthy"

# 2. the defect C19 names: publishing stops across the flash and comes back in one burst. The
# finding has to name the wait the hole fell across, or a reader has to line up two files.
lane "$work/across-flash" 150 390
run across-flash 1 "$work/across-flash"
assert_named "$work/across-flash.out" 'flashed_image' "the hole names the milestone inside it"
echo

# 3. a lane that never published: nothing to judge, and it says so instead of passing
mkdir -p "$work/empty"; : > "$work/empty/live-push.log"; : > "$work/empty/milestones.txt"
run empty 2 "$work/empty"

# 4. one push is not a cadence
mkdir -p "$work/once"
printf '2026-12-22T10:00:00Z pushed console=100 logcat=0 host=0 bytes\n' > "$work/once/live-push.log"
: > "$work/once/milestones.txt"
run once 2 "$work/once"

# 5. a 30 s hole - one skipped push - is inside the bound, so it is not a finding: the check must not cry wolf at the
# cadence a healthy lane actually keeps
lane "$work/inside-bound" 150 150
run inside-bound 0 "$work/inside-bound"

# 6. the publisher tried and the push failed. That is still not a publication - a reader had
# nothing new - and the finding has to say which repair it needs.
lane "$work/push-failed" 150 390
printf '%s HARNESS-LIVELOG-FAILED 51000000000 push rejected or timed out\n' \
  "$(date -u -d "@$(( $(date -u -d '2026-12-22T10:00:00Z' +%s) + 270 ))" '+%Y-%m-%dT%H:%M:%SZ')" \
  >> "$work/push-failed/live-push.log"
run push-failed 1 "$work/push-failed"
assert_named "$work/push-failed.out" 'HARNESS-LIVELOG-FAILED' "the hole names the failed push"
echo

# 7. a capture that cannot be read is refused, not skipped: a check that ignores what it does not
# understand decides on a log it did not read
cp -a "$work/healthy" "$work/malformed"
printf 'this line is not a series row\n' >> "$work/malformed/live-push.log"
run malformed 2 "$work/malformed"

echo "proof: $((total - fails))/$total checks behaved"
[ "$fails" -eq 0 ]
