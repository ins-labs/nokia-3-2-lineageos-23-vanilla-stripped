#!/usr/bin/env bash
# C11: the log agent is a different party from the lane owner, and that is proven before the lane
# starts - not recorded, proven. The lane creates a dedicated unprivileged user, hands it replies/
# and denies it logs/, runs the probe as that user, and records the uid it was refused for beside
# the uid the agent runs as.
#
# What the probe writes, to party-probe.txt and to milestones.txt (the lane's own log):
#   party-probe user=logagent created=yes|already|no command="useradd ..."
#   party-probe lane_uid=<n> lane_user=<name>
#   party-probe agent uid=<n> user=<name>
#   party-probe modes logs=<mode> files=<mode> logs_owner=<uid> replies=<mode> replies_owner=<uid>
#   party-probe attempt=logs-create expect=deny result=denied
#   party-probe attempt=logs-append expect=deny result=denied
#   party-probe attempt=replies-create expect=allow result=allowed
#   party-probe attempt=replies-append expect=allow result=allowed
#   party-probe verdict=OK|FAIL reason=...
#
# The agent's uid reaches the record from two sides: this probe runs as that uid and prints it, and
# the log agent supervisor prints the uid it is running as into party-agent.txt when LOGAGENT_OUT
# is set. CHK-C11-PARTY binds the two, so "the uid the write was refused for" and "the uid the agent
# runs as" have to be the same number.
#
# usage: party-probe.sh <outdir>
# exit:  0 the party separation holds, 1 it does not or could not be established
set -uo pipefail

OUT=${1:?outdir}
USER_NAME=${PARTY_USER:-logagent}
RECORD="$OUT/party-probe.txt"
TREE="$OUT/party-tree"
LOGS="$TREE/logs"
REPLIES="$TREE/replies"
# sudo is how the lane reaches the agent's uid, whether the lane is root (needs no prompt) or the
# runner user (the hosted runner has passwordless sudo). -n so a prompt can never hang a lane.
SUDO="sudo -n"

say() { # line
  printf '%s\n' "$1" >> "$RECORD"
  printf '%s %s\n' "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" "$1" >> "$OUT/milestones.txt"
  printf '%s\n' "$1" >&2
}

chmod -R u+w "$TREE" 2>/dev/null || true
rm -rf "$TREE"; mkdir -p "$LOGS" "$REPLIES"
printf 'seed\n' > "$LOGS/seed.txt"
chmod 0555 "$LOGS"; chmod 0444 "$LOGS/seed.txt"
chmod 0755 "$REPLIES"
: > "$RECORD"

CREATE_CMD="useradd --system --no-create-home --shell /usr/sbin/nologin $USER_NAME"
created=no
if id -u "$USER_NAME" >/dev/null 2>&1; then
  created=already
elif $SUDO useradd --system --no-create-home --shell /usr/sbin/nologin "$USER_NAME" 2>>"$RECORD"; then
  created=yes
else
  say "party-probe user=$USER_NAME created=no command=\"$CREATE_CMD\""
  say "party-probe verdict=FAIL reason=the dedicated user could not be created"
  exit 1
fi
if ! $SUDO true 2>/dev/null; then
  say "party-probe user=$USER_NAME created=$created command=\"$CREATE_CMD\""
  say "party-probe verdict=FAIL reason=sudo is not usable here, so no process can be started as the agent"
  exit 1
fi
AGENT_UID=$(id -u "$USER_NAME")
say "party-probe user=$USER_NAME created=$created command=\"$CREATE_CMD\""
say "party-probe lane_uid=$(id -u) lane_user=$(id -un)"

$SUDO chown "$AGENT_UID" "$REPLIES" 2>>"$RECORD" || true
chmod 0755 "$REPLIES"

BODY="$TREE/party-body.sh"
cat > "$BODY" <<'BODY_EOF'
#!/usr/bin/env bash
set -uo pipefail
LOGS=$1; REPLIES=$2
printf 'agent uid=%s user=%s\n' "$(id -u)" "$(id -un)"
printf 'modes logs=%s files=%s logs_owner=%s replies=%s replies_owner=%s\n' \
  "$(stat -c %a "$LOGS")" "$(stat -c %a "$LOGS/seed.txt")" "$(stat -c %u "$LOGS")" \
  "$(stat -c %a "$REPLIES")" "$(stat -c %u "$REPLIES")"
attempt() { # name path expect mode
  local name=$1 path=$2 expect=$3 mode=$4 rc got
  if [ "$mode" = create ]; then ( : > "$path" ) 2>/dev/null; rc=$?
  else ( printf 'probe\n' >> "$path" ) 2>/dev/null; rc=$?; fi
  [ "$rc" -eq 0 ] && got=allowed || got=denied
  printf 'attempt=%s expect=%s result=%s\n' "$name" "$expect" "$got"
}
attempt logs-create "$LOGS/party.txt" deny create
attempt logs-append "$LOGS/seed.txt" deny append
attempt replies-create "$REPLIES/party.txt" allow create
attempt replies-append "$REPLIES/party.txt" allow append
BODY_EOF
chmod 0755 "$BODY"

out=$($SUDO -u "$USER_NAME" -- "$BODY" "$LOGS" "$REPLIES" 2>&1) || true
say "party-probe agent $(printf '%s' "$out" | sed -n 's/^agent //p')"
say "party-probe $(printf '%s' "$out" | sed -n 's/^modes //p')"

bad=0
for name in logs-create logs-append replies-create replies-append; do
  line=$(printf '%s\n' "$out" | grep -m1 "attempt=$name " || true)
  got=$(printf '%s' "$line" | sed -n 's/.*result=\([a-z]*\).*/\1/p')
  expect=$(printf '%s' "$line" | sed -n 's/.*expect=\([a-z]*\).*/\1/p')
  say "party-probe attempt=$name expect=${expect:-unknown} result=${got:-missing}"
  case "$name" in
    logs-*) [ "$got" = denied ] || bad=1 ;;
    replies-*) [ "$got" = allowed ] || bad=1 ;;
  esac
  [ -n "$got" ] || bad=1
done

if [ "$bad" -eq 0 ]; then
  say "party-probe verdict=OK"
  exit 0
fi
say "party-probe verdict=FAIL reason=the agent could write where it must not, or not where it must"
exit 1
