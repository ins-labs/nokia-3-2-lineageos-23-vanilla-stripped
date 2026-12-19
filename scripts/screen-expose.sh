#!/usr/bin/env bash
# Give a lane a screen a human can open and drive, and say so in the live log.
#
# A hosted runner is not reachable from outside, so each lane starts its screen server and
# then a cloudflared quick tunnel to it. A quick tunnel needs no account and prints a public
# https URL. That URL is public: nothing sensitive goes behind it, and every milestone that
# carries one says so.
#
# usage: screen-expose.sh <outdir> <variant> <port> [label]
set -uo pipefail
cd "$(dirname "$0")"
source ./lib.sh
set +e   # lib.sh turns on errexit; these helpers use "cond && action" lists

OUT=${1:?outdir}
VARIANT=${2:?variant}
PORT=${3:?local port}
LABEL=${4:-$VARIANT}

case "$(uname -m)" in
  aarch64|arm64) CF_ARCH=arm64 ;;
  *)             CF_ARCH=amd64 ;;
esac
CF="$WORK/cloudflared"
if [ ! -x "$CF" ]; then
  curl -fL --retry 4 --retry-delay 3 -o "$CF" \
    "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-$CF_ARCH" \
    > "$OUT/cloudflared-download.log" 2>&1 || { milestone "$OUT" screen-tunnel-failed "could not download cloudflared for $CF_ARCH"; return 1 2>/dev/null || exit 1; }
  chmod +x "$CF"
fi

: > "$OUT/cloudflared.log"
nohup "$CF" tunnel --url "http://127.0.0.1:$PORT" --no-autoupdate >> "$OUT/cloudflared.log" 2>&1 &
CF_PID=$!
echo "$CF_PID" > "$OUT/cloudflared.pid"

url=""
i=0
while [ "$i" -lt 90 ]; do
  url=$(grep -Eo 'https://[a-z0-9-]+\.trycloudflare\.com' "$OUT/cloudflared.log" 2>/dev/null | head -1 || true)
  if [ -n "$url" ]; then
    break
  fi
  i=$((i + 1))
  sleep 1
done
if [ -n "$url" ]; then
  milestone "$OUT" "screen-url-$VARIANT" "$LABEL: $url (public cloudflared quick tunnel - anyone with this link can see and drive the device; nothing sensitive is behind it)"
else
  milestone "$OUT" "screen-url-$VARIANT-failed" "$LABEL: no quick tunnel URL after 60s; see cloudflared.log"
fi
