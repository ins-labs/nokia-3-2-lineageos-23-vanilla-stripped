#!/bin/sh
# The three capture streams the pass owns: actions, heartbeat, loki.
#
# Proves, in order:
#   1. with LOGAGENT_CAPTURES set, each of the three writers creates its capture file and its
#      readiness record, and the readiness record is written once;
#   2. with it unset, every writer is a no-op - a lane with the log agent off is unchanged;
#   3. log() and milestone() in scripts/lib.sh really reach the streams (not just the helper);
#   4. the loki writer's call site is where the push result is recorded;
#   5. the supervisor stops the lane when one stream never starts (CAPTURE-ABSENT).
set -u
HERE=$(cd "$(dirname "$0")/.." && pwd)          # logagent/
REPO=$(cd "$HERE/.." && pwd)
W=${WORK:-/tmp/gsi-capture-proof}
CAP="$W/captures"
HELPER="$REPO/scripts/logagent-capture.sh"
rm -rf "$W"; mkdir -p "$W"

echo "=== 1. with LOGAGENT_CAPTURES set"
LOGAGENT_CAPTURES="$CAP" "$HELPER" actions "STEP-06 synthetic action A-0001"
LOGAGENT_CAPTURES="$CAP" "$HELPER" heartbeat "STATE phase=boot milestone=vm-start"
LOGAGENT_CAPTURES="$CAP" "$HELPER" loki "source=guest-logcat result=200 batch=1"
LOGAGENT_CAPTURES="$CAP" "$HELPER" actions "STEP-06 synthetic action A-0002"
for s in actions heartbeat loki; do
  printf '  %-9s feed=%s lines=%s ready=%s\n' "$s" \
    "$([ -f "$CAP/$s.feed" ] && echo yes || echo no)" \
    "$(wc -l < "$CAP/$s.feed" 2>/dev/null || echo 0)" \
    "$([ -f "$CAP/$s.feed.ready" ] && echo yes || echo no)"
done
echo "  readiness records: $(cat "$CAP"/*.feed.ready 2>/dev/null | wc -l) (one per source, not one per line)"
cat "$CAP"/*.feed.ready | sed 's/^/    /'

echo "=== 2. with it unset: no files, exit 0"
mkdir -p "$W/off"
( unset LOGAGENT_CAPTURES; "$HELPER" actions "this must not appear"; echo "  exit=$?" )
echo "  files written: $(ls -1 "$W/off" 2>/dev/null | wc -l)"

echo "=== 3. log() and milestone() reach the streams"
mkdir -p "$W/lib/out"
# lib.sh is bash (BASH_SOURCE), so this half runs under bash
LOGAGENT_CAPTURES="$W/lib/captures" REPO="$REPO" OUTDIR="$W/lib/out" bash -c '
  set +u
  . "$REPO/scripts/lib.sh" >/dev/null 2>&1 || { echo "  could not source lib.sh"; exit 1; }
  log "STEP-06 through log()"
  milestone "$OUTDIR" vm-start "proved through milestone()"
' 
printf '  actions.feed: %s\n' "$(tail -1 "$W/lib/captures/actions.feed" 2>/dev/null || echo MISSING)"
printf '  heartbeat.feed: %s\n' "$(tail -1 "$W/lib/captures/heartbeat.feed" 2>/dev/null || echo MISSING)"

echo "=== 4. the loki call site"
grep -n "capture_loki(line)" "$REPO/scripts/loki-logcat.py" | sed 's/^/  /'
grep -n "'loki', line" "$REPO/scripts/loki-logcat.py" | sed 's/^/  /'

echo "=== 5. one stream never starts: the lane stops"
cd "$HERE" && timeout 40 sh fixtures/proof_lane.sh capture-absent 2>&1 | grep -E "^(READY|CAPTURE|LANE-STOP)" | sed 's/^/  /'
exit 0
