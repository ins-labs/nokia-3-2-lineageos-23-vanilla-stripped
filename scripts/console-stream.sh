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
# POST /log takes the line's text, posts it to #logs, returns the ts and permalink, and fires the
# wake in the same call. Every emitted line goes there when the endpoint is configured.
LOG_URL=${WAKE_LOG_URL:-https://ins-wake-sender.ins-sherbeeny.workers.dev/log}
WAKE_DISABLE=${WAKE_DISABLE:-0}
if [ -z "$HOOK" ] && [ -z "$TOKEN" ]; then
  echo "console-stream: neither SLACK_BOT_TOKEN nor SLACK_WEBHOOK_URL set; not streaming"
  exit 0
fi
SER="$OUT/serial.log"; MIL="$OUT/milestones.txt"
STATE="$OUT/console-stream.state"; mkdir -p "$STATE"
LOG="$OUT/console-stream.log"
off=0; moff=0
seen_first_image=0; crash=unknown; odsign=0; flashed=0; booted=0; timedout=0; winseen=0
last_hb=0; last_hb_state=""

webhook_post() { # text
  local text=$1 code
  printf '%s' "$text" | python3 -c 'import json,sys; print(json.dumps({"text": sys.stdin.read()}))' > "$STATE/w.json" || return 1
  code=$(curl -sS -o "$STATE/w.resp" -w '%{http_code}' -H 'Content-Type: application/json' \
    --data-binary "@$STATE/w.json" "$HOOK" 2>/dev/null || echo 000)
  printf '%s webhook HTTP %s %s\n' "$(date -u +%H:%M:%S)" "$code" "$(head -c 100 "$STATE/w.resp" 2>/dev/null)" >> "$LOG"
  echo "console-stream: webhook HTTP $code"
  case "$code" in 2*) return 0 ;; *) return 1 ;; esac
}

log_post() { # text -> posts AND wakes; success only when the body says ok:true with a ts
  local text=$1 code verdict
  text=$(printf '%s' "$text" | cut -c1-3400)
  printf '%s' "$text" | python3 -c 'import json,sys; print(json.dumps({"text": sys.stdin.read()}))' > "$STATE/l.json" || return 1
  code=$(curl -sS -m 15 -o "$STATE/l.resp" -w '%{http_code}' -X POST "$LOG_URL" \
    -H 'content-type: application/json' -H "x-wake-key: $WAKE_KEY" \
    --data-binary "@$STATE/l.json" 2>/dev/null || echo 000)
  verdict=$(python3 - "$STATE/l.resp" <<'V'
import json, sys
try:
    d = json.load(open(sys.argv[1]))
except Exception:
    d = {}
if d.get("ok") is True and isinstance(d.get("ts"), str) and d["ts"]:
    print("ok " + d["ts"] + " " + d.get("permalink", ""))
else:
    print("fail " + str(d.get("error", "no_body")))
V
)
  printf '%s log HTTP %s %s\n' "$(date -u +%H:%M:%S)" "$code" "$verdict" >> "$LOG"
  echo "console-stream: log HTTP $code $verdict"
  case "$code:$verdict" in 2*:ok\ *) return 0 ;; esac
  case "$verdict" in
    *bad_text*)
      text=$(printf '%s' "$text" | cut -c1-1200)
      printf '%s' "$text" | python3 -c 'import json,sys; print(json.dumps({"text": sys.stdin.read()}))' > "$STATE/l2.json" || return 2
      code=$(curl -sS -m 15 -o "$STATE/l.resp" -w '%{http_code}' -X POST "$LOG_URL" \
        -H 'content-type: application/json' -H "x-wake-key: $WAKE_KEY" \
        --data-binary "@$STATE/l2.json" 2>/dev/null || echo 000)
      verdict=$(python3 - "$STATE/l.resp" <<'V'
import json, sys
try:
    d = json.load(open(sys.argv[1]))
except Exception:
    d = {}
print("ok" if d.get("ok") is True and isinstance(d.get("ts"), str) and d["ts"] else "fail " + str(d.get("error", "no_body")))
V
)
      printf '%s log-shortened HTTP %s %s\n' "$(date -u +%H:%M:%S)" "$code" "$verdict" >> "$LOG"
      case "$code:$verdict" in 2*:ok) return 0 ;; *) return 2 ;; esac
      ;;
  esac
  return 1
}

# Every emitted line goes to /log, including heartbeat and capture retries.
# The webhook is the fallback for rejection or transport failure, except for bad_text.
error_re='(^|[^[:alnum:]_])(FAIL(ED|URE)?|ERROR)([^[:alnum:]_]|$)'
post() { # text
  local text="run $RUN | $1" rc
  if [ -n "$WAKE_KEY" ] && [ -n "$LOG_URL" ] && [ "$WAKE_DISABLE" != 1 ]; then
    log_post "$text"
    rc=$?
    case "$rc" in
      0|2) sleep 1; return "$rc" ;;
    esac
    echo "console-stream: /log refused, falling back to the webhook once"
  fi
  webhook_post "$text"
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
      while IFS= read -r el; do
        [ -n "$el" ] && post "ERROR | milestone | $el"
      done < <(printf '%s\n' "$newmil" | grep -aE "$error_re" | grep -avE 'HARNESS-WIN-|image-timeout|boot timeout|^[^ ]+ digest ')
      if printf '%s' "$newmil" | grep -qa 'flash-done'; then
        flashed=1; post "flash-done | $(printf '%s' "$newmil" | grep -a 'flash-done' | head -1 | cut -c1-120)"
      fi
      if printf '%s' "$newmil" | grep -qaE 'image-timeout|boot timeout'; then
        timedout=1; post "FAIL | TIMEOUT | $(printf '%s' "$newmil" | grep -aE 'image-timeout|boot timeout' | head -1 | cut -c1-120)"
      fi
    fi
  fi
  # serial: only the events and the heartbeat
  if [ -f "$SER" ]; then
    total=$(stat -c %s "$SER" 2>/dev/null || echo 0)
    if [ "$total" -gt "$off" ]; then
      chunk=$(tail -c +$((off + 1)) "$SER" 2>/dev/null | tr -d '\r')
      off=$total
      while IFS= read -r el; do
        [ -n "$el" ] && post "ERROR | serial | $el"
      done < <(printf '%s\n' "$chunk" | grep -aE "$error_re" | grep -av 'HARNESS-WIN-')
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
      # Route each capture marker through the classifier. Read
      # them out of the whole file by count so a line split across two reads is posted once, and
      # hold back a trailing partial line until its newline lands.
      # grep -c prints 0 AND exits 1 when nothing matches, so `|| echo 0` yields two lines and
      # every later arithmetic use of it is a syntax error. Take the count, then scrub it.
      wintotal=$(grep -ac 'HARNESS-WIN-' "$SER" 2>/dev/null | head -1)
      case "$wintotal" in ''|*[!0-9]*) wintotal=0 ;; esac
      if [ "$wintotal" -gt 0 ] \
         && [ "$(tail -c 1 "$SER" 2>/dev/null | od -An -c | tr -d ' \n')" != '\n' ]; then
        wintotal=$((wintotal - 1))
      fi
      if [ "${wintotal:-0}" -gt "${winseen:-0}" ]; then
        grep -a 'HARNESS-WIN-' "$SER" 2>/dev/null | sed -n "$((winseen + 1)),${wintotal}p" | tr -d '\r' | cut -c1-200 \
          | while IFS= read -r wl; do post "guest | $wl"; done
        winseen=$wintotal
      fi
      if [ "$booted" = 0 ] && printf '%s' "$chunk" | grep -qa 'processing action (sys.boot_completed=1)'; then
        booted=1; post "boot_completed | $(printf '%s' "$chunk" | grep -a 'sys.boot_completed=1' | tail -1 | cut -c1-140)"
      fi
    fi
  fi
  now=$(date +%s)
  # The heartbeat is a message to a human-facing channel that wakes an agent, and at one per 60
  # seconds a 60-minute lane costs sixty turns for sixty lines that carry nothing actionable. It
  # is therefore off unless a lane asks for it: CONSOLE_HEARTBEAT=1 restores the old behaviour.
  # The event posts above are unconditional - boot_completed, flash-done, FAIL, ERROR and the
  # guest HARNESS-WIN lines are the ones worth waking for.
  if [ "${CONSOLE_HEARTBEAT:-0}" = 1 ] && [ $((now - last_hb)) -ge 60 ]; then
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
