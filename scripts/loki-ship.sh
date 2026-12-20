#!/usr/bin/env bash
# Ship a run's guest console and its milestones to Grafana Cloud Loki while the pass runs, and
# prove the stream can be read back with the credentials the repo holds.
#
# usage: loki-ship.sh <outdir> <run id> <variant>
set -uo pipefail
OUT=${1:?outdir}; RUN=${2:-local}; VARIANT=${3:-replica}
URL=${LOKI_URL:-}; USER=${LOKI_USER:-}; TOKEN=${LOKI_TOKEN:-}
if [ -z "$URL" ] || [ -z "$USER" ] || [ -z "$TOKEN" ]; then
  echo "loki-ship: LOKI_URL/LOKI_USER/LOKI_TOKEN not all set; not shipping"
  exit 0
fi
# The secret may hold the host alone or the full push path. Appending blindly to a URL that
# already ended in /loki/api/v1/push produced `.../push/loki/api/v1/push`, which Grafana
# answers with `404 page not found`, and both replica1 and replica2 shipped nothing at all.
URL=${URL%/}
case "$URL" in
  */loki/api/v1/push) PUSH=$URL; BASE=${URL%/loki/api/v1/push} ;;
  */loki/api/v1)      PUSH="$URL/push"; BASE=$URL ;;
  *)                  PUSH="$URL/loki/api/v1/push"; BASE=$URL ;;
esac
QUERY="$BASE/loki/api/v1/query_range"
echo "loki-ship: push $PUSH | query $QUERY"
STATE="$OUT/loki-state"; mkdir -p "$STATE"

json_batch() { # stream path run variant
  python3 - "$@" <<'PY'
import json, sys, time
stream, path, run, variant = sys.argv[1:5]
try:
    raw = open(path, "rb").read().decode("utf-8", "replace")
except OSError:
    raw = ""
lines = [l for l in raw.splitlines() if l.strip()]
if not lines:
    sys.exit(0)
ns = str(time.time_ns())
print(json.dumps({"streams": [{"stream": {"job": "rom-harness", "run": run, "variant": variant, "stream": stream},
                              "values": [[ns, l] for l in lines[-2000:]]}]}))
PY
}

ship() { # stream path
  local stream=$1 path=$2 off_file="$STATE/$1.off" off total
  [ -f "$path" ] || return 0
  off=$(cat "$off_file" 2>/dev/null || echo 0)
  total=$(stat -c %s "$path" 2>/dev/null || echo 0)
  [ "$total" -gt "$off" ] || return 0
  tail -c +$((off + 1)) "$path" > "$STATE/$stream.new" 2>/dev/null || return 0
  json_batch "$stream" "$STATE/$stream.new" "$RUN" "$VARIANT" > "$STATE/$stream.json" || return 0
  [ -s "$STATE/$stream.json" ] || return 0
  code=$(curl -sS -o "$STATE/$stream.body" -w '%{http_code}' -u "$USER:$TOKEN" \
    -H 'Content-Type: application/json' --data-binary "@$STATE/$stream.json" "$PUSH" 2>/dev/null || echo 000)
  echo "$code" > "$STATE/$stream.code"
  if [ "$code" = 204 ] || [ "$code" = 200 ]; then
    echo "$total" > "$off_file"
  else
    echo "loki-ship: $stream push failed HTTP $code at $PUSH: $(head -c 200 "$STATE/$stream.body" 2>/dev/null)" >&2
  fi
}

readback() { # prove the stream answers a LogQL query with this credential
  local q='{job="rom-harness",run="'"$RUN"'"}'
  local code
  code=$(curl -sS -o "$STATE/query.body" -w '%{http_code}' -u "$USER:$TOKEN" \
    --get --data-urlencode "query=$q" --data-urlencode "limit=5" "$QUERY" 2>/dev/null || echo 000)
  echo "$code" > "$STATE/query.code"
  if [ "$code" = 200 ]; then
    echo "loki-readback: OK at $QUERY $(head -c 300 "$STATE/query.body")" >> "$OUT/loki-readback.log"
  else
    echo "loki-readback: HTTP $code at $QUERY $(head -c 200 "$STATE/query.body")" >> "$OUT/loki-readback.log"
  fi
}

n=0
while [ ! -f "$OUT/live-state/stop-loki" ]; do
  ship serial "$OUT/serial.log"
  ship milestones "$OUT/milestones.txt"
  n=$((n + 1))
  [ $((n % 6)) -eq 0 ] && readback
  sleep 5
done
readback
