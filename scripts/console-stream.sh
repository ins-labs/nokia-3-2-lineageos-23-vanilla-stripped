#!/usr/bin/env bash
# Stream a lane's guest serial console to Slack #logs as events, never as raw volume.
#
# One message per meaningful event: the image flash, the first image console line, a boot-state
# change (updatable_crashing on or off, the first odsign keystore error), boot_completed, and the
# image timeout. Between events, a single heartbeat at most once every 60 seconds carrying the
# guest's last timestamp and its current init line. Every line starts with the run id, so two
# lanes in the same channel cannot be confused.
#
# usage: console-stream.sh <outdir> <run id> <variant>
set -uo pipefail
OUT=${1:?outdir}; RUN=${2:-local}; VARIANT=${3:-lane}
HOOK=${SLACK_WEBHOOK_URL:-}
if [ -z "$HOOK" ]; then
  echo "console-stream: SLACK_WEBHOOK_URL not set; not streaming"
  exit 0
fi
SER="$OUT/serial.log"; MIL="$OUT/milestones.txt"
STATE="$OUT/console-stream.state"; mkdir -p "$STATE"
LOG="$OUT/console-stream.log"
off=0; moff=0
seen_first_image=0; crash=unknown; odsign=0; flashed=0; booted=0; timedout=0
last_hb=0; last_hb_state=""

post() { # text
  local text="run $RUN | $1" code
  printf '%s' "$text" | python3 -c 'import json,sys; print(json.dumps({"text": sys.stdin.read()}))' > "$STATE/p.json" || return 0
  code=$(curl -sS -o "$STATE/resp" -w '%{http_code}' -H 'Content-Type: application/json' \
    --data-binary "@$STATE/p.json" "$HOOK" 2>/dev/null || echo 000)
  printf '%s %s HTTP %s\n' "$(date -u +%H:%M:%S)" "$1" "$code" >> "$LOG"
  sleep 1
}

guest_clock() { tail -c 4000 "$SER" 2>/dev/null | grep -ao '\[ *[0-9][0-9]*\.[0-9][0-9]*\]' | tail -1 | tr -d '[] ' ; }
last_init()  { tail -c 4000 "$SER" 2>/dev/null | tr -d '\r' | grep -a 'init: ' | tail -1 | cut -c1-140 ; }

post "stream open | variant $VARIANT | lane console from here"

while [ ! -f "$OUT/live-state/stop-console-stream" ]; do
  # milestones: flash and timeout are events
  if [ -f "$MIL" ]; then
    total=$(stat -c %s "$MIL" 2>/dev/null || echo 0)
    if [ "$total" -gt "$moff" ]; then
      newmil=$(tail -c +$((moff + 1)) "$MIL" 2>/dev/null | tr -d '\r')
      moff=$total
      if printf '%s' "$newmil" | grep -qa 'flash-done'; then
        flashed=1; post "flash-done | $(printf '%s' "$newmil" | grep -a 'flash-done' | head -1 | cut -c1-120)"
      fi
      if printf '%s' "$newmil" | grep -qaE 'image-timeout|boot timeout'; then
        timedout=1; post "TIMEOUT | $(printf '%s' "$newmil" | grep -aE 'image-timeout|boot timeout' | head -1 | cut -c1-120)"
      fi
    fi
  fi
  # serial: only the events and the heartbeat
  if [ -f "$SER" ]; then
    total=$(stat -c %s "$SER" 2>/dev/null || echo 0)
    if [ "$total" -gt "$off" ]; then
      chunk=$(tail -c +$((off + 1)) "$SER" 2>/dev/null | tr -d '\r')
      off=$total
      if [ "$flashed" = 1 ] && [ "$seen_first_image" = 0 ]; then
        fl=$(printf '%s\n' "$chunk" | grep -av '^[[:space:]]*$' | head -1 | cut -c1-140)
        if [ -n "$fl" ]; then seen_first_image=1; post "first image console line | $fl"; fi
      fi
      if [ "$crash" != on ] && printf '%s' "$chunk" | grep -qa 'sys.init.updatable_crashing=1'; then
        crash=on; post "boot state | updatable_crashing ON | $(printf '%s' "$chunk" | grep -a 'updatable_crashing' | tail -1 | cut -c1-120)"
      elif [ "$crash" = on ] && printf '%s' "$chunk" | grep -qa 'sys.init.updatable_crashing=0'; then
        crash=off; post "boot state | updatable_crashing OFF"
      fi
      if [ "$odsign" = 0 ] && printf '%s' "$chunk" | grep -qa 'odsign.*keystore key\|odsign.*Boot stage key absent'; then
        odsign=1; post "odsign | first keystore error | $(printf '%s' "$chunk" | grep -a 'odsign' | grep -a 'keystore key\|Boot stage key' | head -1 | cut -c1-140)"
      fi
      if [ "$booted" = 0 ] && printf '%s' "$chunk" | grep -qa 'processing action (sys.boot_completed=1)'; then
        booted=1; post "boot_completed | $(printf '%s' "$chunk" | grep -a 'sys.boot_completed=1' | tail -1 | cut -c1-140)"
      fi
    fi
  fi
  now=$(date +%s)
  if [ $((now - last_hb)) -ge 60 ]; then
    t=$(guest_clock); li=$(last_init); st="$t|$li"
    if [ "$st" != "$last_hb_state" ] && [ -n "$t" ]; then
      post "heartbeat | guest t=${t}s | $li"
      last_hb_state=$st
    fi
    last_hb=$now
  fi
  sleep 5
done
post "stream closed | $( [ "$booted" = 1 ] && echo boot_completed || ( [ "$timedout" = 1 ] && echo timeout || echo ended-without-boot ) )"
