#!/usr/bin/env bash
# Post the guest console and milestone lines to Grafana Cloud Loki as they are written, so a
# running pass can be read live. One second cadence, one second timeout, silent drop when the
# push fails: logging must never be the reason a pass fails. Nothing secret is sent - only
# kernel console lines and milestone lines.
#
# usage: live-post.sh <outdir> <run_id> <variant>
set -uo pipefail

OUT=${1:?outdir}
RUN_ID=${2:-unknown}
VARIANT=${3:-pass}
SERIAL="$OUT/serial.log"
MILESTONES="$OUT/milestones.txt"
CHUNK="$OUT/.live-post-chunk"
HERE=$(cd "$(dirname "$0")" && pwd)
done_serial=0
done_miles=0
trap 'rm -f "$CHUNK"' EXIT

push() { # source stage
  python3 "$HERE/loki-post.py" "$CHUNK" "$RUN_ID" "$VARIANT" "$1" "$2" || true
}

while [ ! -f "$OUT/live-state/stop" ]; do
  if [ -f "$SERIAL" ]; then
    total=$(wc -l < "$SERIAL" 2>/dev/null || echo 0)
    if [ "$total" -gt "$done_serial" ]; then
      tail -n +$((done_serial + 1)) "$SERIAL" | head -400 > "$CHUNK"
      posted=$(wc -l < "$CHUNK")
      [ "$posted" -gt 0 ] && push serial running
      done_serial=$((done_serial + posted))
    fi
  fi
  if [ -f "$MILESTONES" ]; then
    total=$(wc -l < "$MILESTONES" 2>/dev/null || echo 0)
    if [ "$total" -gt "$done_miles" ]; then
      tail -n +$((done_miles + 1)) "$MILESTONES" > "$CHUNK"
      posted=$(wc -l < "$CHUNK")
      [ "$posted" -gt 0 ] && push milestone "$(tail -1 "$CHUNK" | awk '{print $2}')"
      done_miles=$((done_miles + posted))
    fi
  fi
  sleep 1
done
