#!/system/bin/sh
# Call home when the guest is up, then poll for commands and return their output.
#
# A timed script can only tell you what it was told to look at. This gives a live channel from
# inside the image: the guest announces itself, and then asks for work.
#
# Two endpoints, both plain HTTP and neither carrying a credential:
#   - the announce/result channel is a public relay topic; anything posted there is readable from
#     outside without a token, so a stolen image leaks nothing but a topic name;
#   - the command channel is a file in our own repository, so the only thing that can issue a
#     command is someone who can commit to it.
#
# Nothing here can fix a broken boot: with no route there is no phone-home, and the console says
# so rather than pretending.
OUT=/dev/ttyAMA0
say() { echo "$*" > $OUT; }

[ -f /vendor/etc/harness-phonehome.env ] && . /vendor/etc/harness-phonehome.env
TOPIC=${PHONEHOME_TOPIC:-}
CMDSRC=${PHONEHOME_CMDSRC:-}
say "PHONEHOME-ENTER topic=${TOPIC:-none} cmdsrc=${CMDSRC:-none} uptime=$(cut -d. -f1 /proc/uptime)"
[ -n "$TOPIC" ] || { say "PHONEHOME-OFF no topic"; exit 0; }

RELAY="http://ntfy.sh/$TOPIC"
i=0
# Wait for a default route: without one there is nothing to call home with, and saying that on
# the console is the useful outcome.
while [ "$i" -lt 600 ]; do
  if ip route 2>/dev/null | grep -q '^default'; then break; fi
  sleep 2; i=$((i + 2))
done
if ! ip route 2>/dev/null | grep -q '^default'; then
  say "PHONEHOME-NO-ROUTE after ${i}s: no default route, guest cannot reach the internet"
  exit 0
fi
say "PHONEHOME-ROUTE $(ip route 2>/dev/null | head -2 | tr '\n' ' ')"

BC=$(getprop sys.boot_completed 2>/dev/null)
UP=$(cut -d. -f1 /proc/uptime)
BODY="boot_completed=${BC:-unset} uptime=${UP}s run=${PHONEHOME_RUN:-unknown} ip=$(ip addr 2>/dev/null | grep -m1 'inet ' | tr -s ' ')"
R=$(curl -sS -m 10 -d "$BODY" "$RELAY" 2>&1)
say "PHONEHOME-ANNOUNCED rc=$? body=[$BODY] reply=[$(echo "$R" | head -1)]"

# Command poll: fetch the command file, run it if it changed, post the output back.
LAST=""
n=0
while [ "$n" -lt 240 ]; do
  if [ -n "$CMDSRC" ]; then
    C=$(curl -sS -m 10 "$CMDSRC" 2>/dev/null | head -c 4000)
    if [ -n "$C" ] && [ "$C" != "$LAST" ] && ! echo "$C" | grep -q '^# empty'; then
      LAST="$C"
      say "PHONEHOME-CMD-RUN uptime=$(cut -d. -f1 /proc/uptime)"
      O=$(echo "$C" | /system/bin/sh 2>&1 | head -c 3000)
      say "PHONEHOME-CMD-OUT [$(echo "$O" | tr '\n' '|')]"
      curl -sS -m 10 -d "cmd-out run=${PHONEHOME_RUN:-unknown}: $(echo "$O" | tr '\n' '|' | head -c 1500)" "$RELAY" >/dev/null 2>&1
    fi
  fi
  sleep 5
  n=$((n + 1))
done
say "PHONEHOME-DONE uptime=$(cut -d. -f1 /proc/uptime)"
