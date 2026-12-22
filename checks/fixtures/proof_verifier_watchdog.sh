#!/usr/bin/env bash
# checks/fixtures/proof_verifier_watchdog.sh - make CHK-VERIFIER-WATCHDOG refuse a dead verifier.
#
# B10 says a crashed verifier is a FAIL and gives it two tests: a heartbeat older than 20 s, or a pid
# that is dead. Both are decidable from a capture, so every case here is a synthetic lane - a
# heartbeat file and a pid file this script writes - and the check is decided on the record alone.
#
#   usage: checks/fixtures/proof_verifier_watchdog.sh
#   exit:  0 when every case behaved, 1 when one did not
set -uo pipefail

here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
capture="$repo/checks/capture_watchdog.sh"
check="$repo/checks/check_verifier_watchdog.py"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

fails=0
total=0
report() {  # report <name> <expected exit> <actual exit>
  total=$((total + 1))
  if [ "$2" -eq "$3" ]; then echo "    exit: $3 (expected $2)  PASS"
  else echo "    exit: $3 (expected $2)  FAIL"; fails=$((fails + 1)); fi
}
named() {  # named <file> <pattern> <what>
  total=$((total + 1))
  if grep -q "$2" "$1"; then echo "    $3  PASS"; else echo "    $3  FAIL"; fails=$((fails + 1)); fi
}

lane() {  # lane <dir> <first> <last> <step> - heartbeats from <first> to <last> every <step> seconds
  local dir=$1 first=$2 last=$3 step=$4 base t
  mkdir -p "$dir/captures"
  base=$(date -u -d '2026-12-22T12:00:00Z' +%s)
  : > "$dir/captures/heartbeat.feed"
  t=$first
  while [ "$t" -le "$last" ]; do
    date -u -d "@$(( base + t ))" '+%Y-%m-%dT%H:%M:%SZ' >> "$dir/captures/heartbeat.feed"
    t=$((t + step))
  done
}

run() {  # run <name> <expected> <dir> [extra args]
  local name=$1 expected=$2 dir=$3
  shift 3
  "$capture" "$dir/captures" "$@" > "$work/$name.txt" 2>&1
  python3 "$check" "$work/$name.txt" --now 2026-12-22T12:00:50Z > "$work/$name.out" 2>&1
  local rc=$?
  sed 's/^/    /' "$work/$name.out"
  report "$name" "$expected" "$rc"
  echo
}

echo "== a verifier breathing every 5 s: passes"
lane "$work/alive" 0 45 5
run alive 0 "$work/alive"

echo "== a verifier that stopped 45 s ago: stale, refused"
lane "$work/stale" 0 5 5
run stale 1 "$work/stale"

echo "== a verifier that stopped for 60 s and came back: a gap, refused even though the last beat is fresh"
lane "$work/gap" 0 5 5
for t in 45 50; do date -u -d "@$(( $(date -u -d '2026-12-22T12:00:00Z' +%s) + t ))" '+%Y-%m-%dT%H:%M:%SZ' >> "$work/gap/captures/heartbeat.feed"; done
run gap 1 "$work/gap"
named "$work/gap.out" 'WATCHDOG-GAP' "the finding names the gap"

echo "== a pid the lane started that is gone: refused, whatever the heartbeat says"
lane "$work/dead" 0 45 5
printf '999999\n' > "$work/dead/pid"
run dead 1 "$work/dead" "$work/dead/pid"
named "$work/dead.out" 'WATCHDOG-PID-DEAD' "the finding names the dead pid"

echo "== a pid that is alive (this shell): the pid test does not fire"
lane "$work/live-pid" 0 45 5
printf '%s\n' "$$" > "$work/live-pid/pid"
run live-pid 0 "$work/live-pid" "$work/live-pid/pid"

echo "== no heartbeat at all: nothing to judge, and it says so"
mkdir -p "$work/none/captures"
run none 2 "$work/none"
named "$work/none.out" 'WATCHDOG-NOT-RECORDED' "the finding says there is no record"

echo "proof: $((total - fails))/$total cases behaved"
[ "$fails" -eq 0 ]
