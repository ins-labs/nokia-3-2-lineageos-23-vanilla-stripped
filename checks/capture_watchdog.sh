#!/usr/bin/env bash
# checks/capture_watchdog.sh - the verifier's own liveness, as a series.
#
# B10: "Verifier crash = FAIL; watchdog `verifier.alive` age >20 s or PID dead = FAIL/kill". The
# verifier writes a heartbeat line as it runs, and the lane keeps the pid it started. Both are
# already on disk; this capture puts them in one shape so the check decides without guessing.
#
#   usage: checks/capture_watchdog.sh <captures-dir> [pid-file]
#   output:
#     # watchdog capture: dir=<path> pid=<n|missing> pid_alive=<yes|no|unknown> lines=<n>
#     # columns: utc
#     <utc>
set -uo pipefail

dir=${1:?usage: capture_watchdog.sh <captures-dir> [pid-file]}
pidfile=${2:-}
feed=""
for cand in "$dir/heartbeat.feed" "$dir/verifier.alive"; do
  [ -s "$cand" ] && { feed=$cand; break; }
done

pid=missing; alive=unknown
if [ -n "$pidfile" ] && [ -s "$pidfile" ]; then
  pid=$(tr -dc '0-9' < "$pidfile" 2>/dev/null | head -c 12)
  if [ -n "${pid:-}" ] && kill -0 "$pid" 2>/dev/null; then alive=yes; else alive=no; fi
fi

lines=0
[ -n "$feed" ] && lines=$(grep -cE '^[0-9]{4}-[0-9]{2}-[0-9]{2}T' "$feed" 2>/dev/null || echo 0)
printf '# watchdog capture: dir=%s pid=%s pid_alive=%s lines=%s\n' "$dir" "$pid" "$alive" "$lines"
printf '# columns: utc\n'
[ -n "$feed" ] && grep -E '^[0-9]{4}-[0-9]{2}-[0-9]{2}T' "$feed" 2>/dev/null | cut -c1-20 | sort -u
