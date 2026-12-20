#!/usr/bin/env bash
# Post a run's progress to Slack #logs through SLACK_WEBHOOK_URL while the pass runs.
#
# Contract (Sherbo, via main):
#   - header of every message is a fenced block: `source: <branch> | <run> | <stage> | <stream>`
#   - immediate on a milestone line, an error/fatal, a stage transition or an adb/flash state change
#   - otherwise a digest at most once every 60s: stage, guest clock, console size, last line
#   - never more than one message per 10s; anything inside that window merges into the next message
#   - never a message that repeats the previous state
#
# usage: slack-ship.sh <outdir> <run id> <variant> <branch>
set -uo pipefail
OUT=${1:?outdir}; RUN=${2:-local}; VARIANT=${3:-replica}; BRANCH=${4:-unknown}
HOOK=${SLACK_WEBHOOK_URL:-}
# #logs does not reach main: its first post from the run was in the channel and produced no
# inbound event. An app mention is delivered as its own event type, so every post now opens
# with one, outside the code fence, before the header block.
MENTION=${SLACK_MENTION-U0C8EE0RXQE}
# #logs is readable but does not wake main. A second webhook bound to the channel that does
# reach it gets one short pointer line per dispatch, stage change and fatal - never a log body.
RACE=${SLACK_RACE_WEBHOOK_URL:-}
if [ -z "$HOOK" ]; then
  echo "slack-ship: SLACK_WEBHOOK_URL not set; not posting"
  exit 0
fi
STATE="$OUT/slack-state"; mkdir -p "$STATE"
LOG="$OUT/slack-ship.log"
SER="$OUT/serial.log"; MIL="$OUT/milestones.txt"
STAGE="dispatched"
soff=0; moff=0
last_state=""; last_post=0; last_digest=0; prev_stage=""
queue=""

# Immediate serial patterns: a fatal, a failure, an adb/flash state change.
IMMEDIATE='FAIL|FATAL|Kernel panic|Fatal signal|SIGABRT|dyntransition|adbd|fastboot|flash-done|misc-bcb'

post() { # stream body
  local stream=$1 body=$2 text code
  text="<@$MENTION>"$'\n''```source: '"$BRANCH"' | '"$RUN"' | '"$STAGE"' | '"$stream"'```'$'\n'"$body"
  printf '%s' "$text" | python3 -c 'import json,sys; print(json.dumps({"text": sys.stdin.read()}))' > "$STATE/payload.json" || return 0
  [ -s "$STATE/payload.json" ] || return 0
  code=$(curl -sS -o "$STATE/resp" -w '%{http_code}' -H 'Content-Type: application/json' \
    --data-binary "@$STATE/payload.json" "$HOOK" 2>/dev/null || echo 000)
  printf '%s %s HTTP %s %s\n' "$(date -u +%H:%M:%S)" "$stream" "$code" "$(head -c 160 "$STATE/resp" 2>/dev/null)" >> "$LOG"
  echo "slack-ship: $stream post HTTP $code"
}

pointer() { # one short line to the channel that reaches main
  local text=$1 code
  [ -n "$RACE" ] || return 0
  printf '%s' "$text" | python3 -c 'import json,sys; print(json.dumps({"text": sys.stdin.read()}))' > "$STATE/race.json" || return 0
  code=$(curl -sS -o "$STATE/race.resp" -w '%{http_code}' -H 'Content-Type: application/json' \
    --data-binary "@$STATE/race.json" "$RACE" 2>/dev/null || echo 000)
  printf '%s race HTTP %s %s\n' "$(date -u +%H:%M:%S)" "$code" "$(head -c 120 "$STATE/race.resp" 2>/dev/null)" >> "$LOG"
  echo "slack-ship: pointer HTTP $code"
}

stage_from_milestone() { # last milestone line -> short stage label
  case "$1" in
    *base-vm-boot_completed*) echo "base boot done" ;;
    *adb-base-ready*)         echo "base adb" ;;
    *base-probe*)             echo "base probe" ;;
    *fastbootd-up*)           echo "fastbootd" ;;
    *flash-done*)             echo "image flashed" ;;
    *image-boot_completed*)   echo "image boot done" ;;
    *FAIL*)                   echo "FAILED" ;;
    "")                       echo "$STAGE" ;;
    *)                        echo "$(printf '%s' "$1" | sed -E 's/^[0-9T:-]+Z //; s/[^A-Za-z0-9_.-].*$//' | cut -c1-40)" ;;
  esac
}

guest_clock() { tail -c 4000 "$SER" 2>/dev/null | grep -ao '\[ *[0-9][0-9]*\.[0-9][0-9]*\]' | tail -1 | tr -d '[] ' ; }
last_line()   { tail -c 4000 "$SER" 2>/dev/null | tr -d '\r' | grep -v '^[[:space:]]*$' | tail -1 | cut -c1-220 ; }

post serial "dispatched: branch ${BRANCH}, variant ${VARIANT}, run ${RUN}"
pointer "run ${RUN} | dispatched | logs in #logs"
last_post=$(date +%s); last_digest=$last_post

while [ ! -f "$OUT/live-state/stop-slack" ] && [ ! -f "$OUT/live-state/stop-loki" ]; do
  # milestones: every new line is a stage transition, post it verbatim
  if [ -f "$MIL" ]; then
    total=$(stat -c %s "$MIL" 2>/dev/null || echo 0)
    if [ "$total" -gt "$moff" ]; then
      newmil=$(tail -c +$((moff + 1)) "$MIL" 2>/dev/null | tr -d '\r' | grep -v '^[[:space:]]*$')
      moff=$total
      if [ -n "$newmil" ]; then
        STAGE=$(stage_from_milestone "$(printf '%s\n' "$newmil" | tail -1)")
        if [ "$STAGE" != "$prev_stage" ]; then
          pointer "run ${RUN} | ${STAGE} | logs in #logs"
          prev_stage=$STAGE
        fi
        queue+="$newmil"$'\n'
      fi
    fi
  fi
  # serial: only the immediate patterns leave the console volume and reach Slack
  if [ -f "$SER" ]; then
    total=$(stat -c %s "$SER" 2>/dev/null || echo 0)
    if [ "$total" -gt "$soff" ]; then
      news=$(tail -c +$((soff + 1)) "$SER" 2>/dev/null | tr -d '\r' | grep -aE "$IMMEDIATE" | grep -v '^[[:space:]]*$')
      soff=$total
      if [ -n "$news" ]; then
        queue+="$(printf '%s\n' "$news" | tail -40)"$'\n'
      fi
    fi
  fi

  now=$(date +%s)
  if [ -n "$queue" ]; then
    if [ $((now - last_post)) -ge 10 ]; then
      batch="$(printf '%s' "$queue" | head -60)"
      post serial "$batch"
      if printf '%s' "$batch" | grep -qaE 'FAIL|FATAL|Kernel panic'; then
        pointer "run ${RUN} | FAIL $(printf '%s' "$batch" | grep -aE 'FAIL|FATAL|Kernel panic' | head -1 | cut -c1-100) | logs in #logs"
      fi
      queue=""
      last_post=$now; last_digest=$now
    fi
  elif [ $((now - last_digest)) -ge 60 ]; then
    t=$(guest_clock); sz=$(stat -c %s "$SER" 2>/dev/null || echo 0); ll=$(last_line)
    st="$STAGE|$t|$sz|$ll"
    if [ "$st" != "$last_state" ]; then
      post digest "stage: $STAGE"$'\n'"guest clock: ${t:-?}s"$'\n'"console: $sz B"$'\n'"last line: ${ll:-none}"
      last_state=$st
    fi
    last_digest=$now; last_post=$now
  fi
  sleep 5
done
[ -n "$queue" ] && post serial "$(printf '%s' "$queue" | head -60)"
