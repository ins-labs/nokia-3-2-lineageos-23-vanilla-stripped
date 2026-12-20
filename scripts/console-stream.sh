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
TOKEN=${SLACK_BOT_TOKEN:-}
CHANNEL=${SLACK_CHANNEL:-C0CUALK9KGA}
WAKE_KEY=${WAKE_KEY:-}
WAKE_URL=${WAKE_URL:-https://ins-wake-sender.ins-sherbeeny.workers.dev/wake}
WAKE_DISABLE=${WAKE_DISABLE:-0}
if [ -z "$HOOK" ] && [ -z "$TOKEN" ]; then
  echo "console-stream: neither SLACK_BOT_TOKEN nor SLACK_WEBHOOK_URL set; not streaming"
  exit 0
fi
SER="$OUT/serial.log"; MIL="$OUT/milestones.txt"
STATE="$OUT/console-stream.state"; mkdir -p "$STATE"
LOG="$OUT/console-stream.log"
off=0; moff=0
seen_first_image=0; crash=unknown; odsign=0; flashed=0; booted=0; timedout=0
last_hb=0; last_hb_state=""

# post <text> [wake]
# With a bot token the post goes through chat.postMessage, which returns a ts, so the message has a
# permalink and the wake endpoint can be called with it. With only a webhook it still posts, but
# there is no ts and therefore no wake.
post() { # text [wake]
  local text="run $RUN | $1" want_wake=${2:-no} code ts link
  if [ -n "$TOKEN" ]; then
    printf '%s' "$text" | python3 -c 'import json,sys; print(json.dumps({"channel": sys.argv[1], "text": sys.stdin.read(), "unfurl_links": False}))' "$CHANNEL" > "$STATE/p.json" || return 0
    code=$(curl -sS -o "$STATE/resp" -w '%{http_code}' -H "Authorization: Bearer $TOKEN" \
      -H 'Content-Type: application/json; charset=utf-8' --data-binary "@$STATE/p.json" \
      https://slack.com/api/chat.postMessage 2>/dev/null || echo 000)
    ts=$(python3 - "$STATE/resp" <<'TS'
import json, sys
try:
    d = json.load(open(sys.argv[1]))
except Exception:
    d = {}
print(d.get("ts", "") if d.get("ok") else "")
TS
)
    printf '%s %s postMessage HTTP %s ts=%s %s\n' "$(date -u +%H:%M:%S)" "$1" "$code" "${ts:-none}" "$(head -c 120 "$STATE/resp" 2>/dev/null)" >> "$LOG"
    echo "console-stream: $1 postMessage HTTP $code ts=${ts:-none}"
    if [ -z "$ts" ] && [ -n "$HOOK" ]; then
      # A token Slack refuses (account_inactive, invalid_auth, not_in_channel) must not cost us the
      # log line: fall back to the webhook, which needs no identity, and say why.
      printf '%s' "$text" | python3 -c 'import json,sys; print(json.dumps({"text": sys.stdin.read()}))' > "$STATE/p2.json" || true
      code=$(curl -sS -o "$STATE/resp2" -w '%{http_code}' -H 'Content-Type: application/json' \
        --data-binary "@$STATE/p2.json" "$HOOK" 2>/dev/null || echo 000)
      printf '%s %s webhook-fallback HTTP %s (no ts, no wake) %s\n' "$(date -u +%H:%M:%S)" "$1" "$code" "$(head -c 120 "$STATE/resp" 2>/dev/null)" >> "$LOG"
      echo "console-stream: $1 webhook-fallback HTTP $code"
    fi
    if [ -n "$ts" ]; then
      link="https://inssherbo.slack.com/archives/$CHANNEL/p${ts//./}"
      if [ "$want_wake" = wake ] && [ -n "$WAKE_KEY" ] && [ "$WAKE_DISABLE" != 1 ]; then
        code=$(curl -sS -m 10 -o "$STATE/wake.resp" -w '%{http_code}' -X POST "$WAKE_URL" \
          -H 'content-type: application/json' -H "x-wake-key: $WAKE_KEY" \
          --data-binary "{\"link\":\"$link\"}" 2>/dev/null || echo 000)
        printf '%s wake HTTP %s %s\n' "$(date -u +%H:%M:%S)" "$code" "$(head -c 160 "$STATE/wake.resp" 2>/dev/null)" >> "$LOG"
        echo "console-stream: wake HTTP $code"
      fi
    fi
  else
    printf '%s' "$text" | python3 -c 'import json,sys; print(json.dumps({"text": sys.stdin.read()}))' > "$STATE/p.json" || return 0
    code=$(curl -sS -o "$STATE/resp" -w '%{http_code}' -H 'Content-Type: application/json' \
      --data-binary "@$STATE/p.json" "$HOOK" 2>/dev/null || echo 000)
    printf '%s %s webhook HTTP %s (no ts, no wake)\n' "$(date -u +%H:%M:%S)" "$1" "$code" >> "$LOG"
    echo "console-stream: $1 webhook HTTP $code"
  fi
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
        flashed=1; post "flash-done | $(printf '%s' "$newmil" | grep -a 'flash-done' | head -1 | cut -c1-120)" wake
      fi
      if printf '%s' "$newmil" | grep -qaE 'image-timeout|boot timeout'; then
        timedout=1; post "TIMEOUT | $(printf '%s' "$newmil" | grep -aE 'image-timeout|boot timeout' | head -1 | cut -c1-120)" wake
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
        if [ -n "$fl" ]; then seen_first_image=1; post "first image console line | $fl" wake; fi
      fi
      if [ "$crash" != on ] && printf '%s' "$chunk" | grep -qa 'sys.init.updatable_crashing=1'; then
        crash=on; post "boot state | updatable_crashing ON | $(printf '%s' "$chunk" | grep -a 'updatable_crashing' | tail -1 | cut -c1-120)" wake
      elif [ "$crash" = on ] && printf '%s' "$chunk" | grep -qa 'sys.init.updatable_crashing=0'; then
        crash=off; post "boot state | updatable_crashing OFF" wake
      fi
      if [ "$odsign" = 0 ] && printf '%s' "$chunk" | grep -qa 'odsign.*keystore key\|odsign.*Boot stage key absent'; then
        odsign=1; post "odsign | first keystore error | $(printf '%s' "$chunk" | grep -a 'odsign' | grep -a 'keystore key\|Boot stage key' | head -1 | cut -c1-140)" wake
      fi
      if [ "$booted" = 0 ] && printf '%s' "$chunk" | grep -qa 'processing action (sys.boot_completed=1)'; then
        booted=1; post "boot_completed | $(printf '%s' "$chunk" | grep -a 'sys.boot_completed=1' | tail -1 | cut -c1-140)" wake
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
post "stream closed | $( [ "$booted" = 1 ] && echo boot_completed || ( [ "$timedout" = 1 ] && echo timeout || echo ended-without-boot ) )" wake
