#!/bin/sh
# Append one line to a §15.1 capture file, and record that the stream is live.
#
#   logagent-capture.sh <source> <line...>
#
# The pass calls this for the three sources it owns: `actions` (step output),
# `heartbeat` (STATE/EVENTS) and `loki` (the push result).  The forwarder is the
# only writer of logs/<run>/<source>; this is the only writer of the capture
# file it tails.
#
# No-op when LOGAGENT_CAPTURES is unset, so a lane with the log agent off is
# byte-for-byte the lane it is today.
#
# On the first line of each source it writes <source>.feed.ready once.  That
# file is what the supervisor waits for: a source whose capture never started is
# a named stop (`CAPTURE-ABSENT`), never an empty stream that the forwarder's
# own heartbeats make look alive.
set -u
src=${1:-}
[ -n "${LOGAGENT_CAPTURES:-}" ] || exit 0
shift || true
if [ -z "$src" ]; then
  echo "logagent-capture: usage: $0 <source> <line...>" >&2
  exit 2
fi
mkdir -p "$LOGAGENT_CAPTURES"
now=$(date -u '+%Y-%m-%dT%H:%M:%SZ')
printf '%s %s\n' "$now" "$*" >> "$LOGAGENT_CAPTURES/$src.feed"
if [ ! -f "$LOGAGENT_CAPTURES/$src.feed.ready" ]; then
  printf 'CAPTURE-READY src=%s transport=%s utc=%s pid=%s\n' \
    "$src" "${LOGAGENT_CAPTURE_TRANSPORT:-pass}" "$now" "$$" > "$LOGAGENT_CAPTURES/$src.feed.ready"
fi
exit 0
