#!/usr/bin/env bash
# Post the guest console to the log receiver as it is written, so the run can be read live.
# One second cadence, one second timeout, and a dropped line is better than a stalled boot:
# logging must never be the reason a pass fails. Nothing secret goes out - only the kernel
# console lines and the milestone lines, which contain no credentials.
#
# usage: live-post.sh <outdir> <receiver-url>
set -uo pipefail

OUT=${1:?outdir}
URL=${2:?receiver url}
SERIAL="$OUT/serial.log"
MILESTONES="$OUT/milestones.txt"
CHUNK="$OUT/.live-post-chunk"
done_serial=0
done_miles=0
trap 'rm -f "$CHUNK"' EXIT

post() { # file
  curl -sS --max-time 1 --retry 0 -X POST --data-binary "@$CHUNK" "$URL" >/dev/null 2>&1 || true
}

while [ ! -f "$OUT/live-state/stop" ]; do
  if [ -f "$SERIAL" ]; then
    total=$(wc -l < "$SERIAL" 2>/dev/null || echo 0)
    if [ "$total" -gt "$done_serial" ]; then
      tail -n +$((done_serial + 1)) "$SERIAL" | head -400 > "$CHUNK"
      posted=$(wc -l < "$CHUNK")
      [ "$posted" -gt 0 ] && post serial
      done_serial=$((done_serial + posted))
    fi
  fi
  if [ -f "$MILESTONES" ]; then
    total=$(wc -l < "$MILESTONES" 2>/dev/null || echo 0)
    if [ "$total" -gt "$done_miles" ]; then
      tail -n +$((done_miles + 1)) "$MILESTONES" > "$CHUNK"
      posted=$(wc -l < "$CHUNK")
      [ "$posted" -gt 0 ] && post milestones
      done_miles=$((done_miles + posted))
    fi
  fi
  sleep 1
done
