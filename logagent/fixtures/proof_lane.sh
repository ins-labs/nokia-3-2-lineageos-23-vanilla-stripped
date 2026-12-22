#!/bin/sh
# The lane wiring, proved per case on a local origin.  No lane dispatch, no credential, no push.
#
#   sh fixtures/proof_lane.sh unconfigured   # no grader repo configured -> LANE-STOP, nothing started
#   sh fixtures/proof_lane.sh guest-absent   # no guest lines -> GUEST-FEED-ABSENT, lane stops
#   sh fixtures/proof_lane.sh handover-failed # the halt-ready push is refused -> LANE-STOP, "tried and failed"
#   sh fixtures/proof_lane.sh capture-absent  # a pass stream never starts -> CAPTURE-ABSENT, lane stops
#   sh fixtures/proof_lane.sh pending        # handover recorded, no verdict yet -> HANDOVER-PENDING
#   sh fixtures/proof_lane.sh fail           # the grader's verdict says FAIL -> ALERT printed, then the kill
#   sh fixtures/proof_lane.sh clean          # the grader's verdict says PASS -> the lane reports it, never concludes it
#
# The grader is a second process on the same local origin, standing in for the other party's
# scheduled CI: the lane never starts it, never writes moos/ack or moos/verdict, and holds no
# key to them.  What the lane writes is ins/halt-ready/<run> — the handover — and nothing else.
set -u
HERE=$(cd "$(dirname "$0")/.." && pwd)          # logagent/
ROOT=${WORK:-/tmp/gsi-lane-proof}
CHK=${CHK:-}
CASE=${1:-pending}
W="$ROOT/$CASE"
CAP="$W/captures"
PGID="$W/lane.pgid"
RUN="lane-$CASE"

# a case that timed out leaves its children behind; they would push into the next run's
# origin, so clear them first.  The bracket keeps this pattern from matching itself.
pkill -f "gsi[-]lane-proof" 2>/dev/null || true
sleep 0.5
rm -rf "$W"; mkdir -p "$CAP"
export LOGAGENT_WORK="$W/agent"
export LOGAGENT_RUN="$RUN"
export LOGAGENT_CAPTURES="$CAP"
export LOGAGENT_CONSOLE="$CAP/serial.log"
export LOGAGENT_LANE_PGID="$PGID"
export LOGAGENT_GRADER_REPO="$W/agent/origin.git"

case "$CASE" in
  unconfigured) LANE_ARGS=""; SUP_ARGS=""; unset LOGAGENT_GRADER_REPO ;;
  guest-absent) LANE_ARGS="--no-guest"; SUP_ARGS="--guest-ready-wait 3" ;;
  pending)      LANE_ARGS=""; SUP_ARGS="--handover-wait 6 --poll-s 2" ;;
  handover-failed) LANE_ARGS=""; SUP_ARGS="--fail-handover" ;;
  capture-absent) LANE_ARGS="--no-ready loki"; SUP_ARGS="--capture-wait 5" ;;
  fail)         LANE_ARGS=""; SUP_ARGS="--handover-wait 40 --poll-s 2" ;;
  clean)        LANE_ARGS=""; SUP_ARGS="--handover-wait 45 --poll-s 2" ;;
  *) echo "unknown case $CASE" >&2; exit 2 ;;
esac

echo "=== case $CASE"
if [ "$CASE" = unconfigured ]; then
  python3 "$HERE/bin/lanesupervisor.py" --work "$LOGAGENT_WORK" --run "$RUN" \
      --captures "$CAP" --console "$CAP/serial.log" --lane-pgid-file "$PGID" 2>&1
  echo "--- supervisor exit=$?"
  exit 0
fi

python3 "$HERE/fixtures/fake_lane.py" --captures "$CAP" --pgid-file "$PGID" $LANE_ARGS \
    > "$W/fake-lane.out" 2>&1 &
LANE=$!
for _ in $(seq 1 50); do [ -f "$PGID" ] && break; sleep 0.1; done
echo "--- lane pid=$LANE pgid=$(cat "$PGID" 2>/dev/null)"

# the grader, started here only because this is a proof: in a lane it is the other party's cron
start_grader() {
  case "$1" in
    fail) python3 "$HERE/bin/logagent.py" --work "$LOGAGENT_WORK" --no-replies > "$W/grader.log" 2>&1 &
          sleep 2
          python3 "$HERE/bin/verifier.py" --work "$LOGAGENT_WORK" --reply-timeout 8 >> "$W/grader.log" 2>&1 & ;;
    clean) python3 "$HERE/bin/logagent.py" --work "$LOGAGENT_WORK" > "$W/grader.log" 2>&1 &
          sleep 2
          python3 "$HERE/bin/verifier.py" --work "$LOGAGENT_WORK" --reply-timeout 8 >> "$W/grader.log" 2>&1 & ;;
  esac
}

python3 "$HERE/bin/lanesupervisor.py" --work "$LOGAGENT_WORK" --run "$RUN" \
    --captures "$CAP" --console "$CAP/serial.log" --lane-pgid-file "$PGID" $SUP_ARGS \
    > "$W/supervisor.out" 2>&1 &
SUP=$!
case "$CASE" in
  fail|clean)
    for _ in $(seq 1 40); do grep -q "^HANDOVER " "$W/supervisor.out" 2>/dev/null && break; sleep 0.5; done
    start_grader "$CASE"
    ;;
esac
wait "$SUP"; RC=$?
cat "$W/supervisor.out"
echo "--- supervisor exit=$RC"

case "$CASE" in
  handover-failed)
    grep -n "LANE-STOP\|HANDOVER " "$W/supervisor.out" || true
    ;;
  clean|pending)
    echo "--- the lane's own half of the check (the countdown verdict is the grader's)"
    if [ -n "$CHK" ] && [ -f "$CHK" ]; then
      python3 "$CHK" --run-dir "$LOGAGENT_WORK/logs/$RUN" --logs-only 2>&1 | tail -10
    else
      echo "CHK not set: set CHK=/path/checks/check_logtest.py"
    fi
    echo "--- the handover the lane pushed"
    python3 - "$LOGAGENT_WORK" "$RUN" <<'PY'
import subprocess, sys
work, run = sys.argv[1], sys.argv[2]
p = subprocess.run(["git", "-C", work + "/attempt", "fetch", "-q", "origin",
                    f"ins/halt-ready/{run}"], capture_output=True, text=True)
q = subprocess.run(["git", "-C", work + "/attempt", "show", "FETCH_HEAD:halt-ready.json"],
                   capture_output=True, text=True)
print(q.stdout if q.returncode == 0 else "no halt-ready.json on the origin")
PY
    ;;
  fail)
    echo "--- order proof: the alert line must come before the kill line"
    grep -n "^ALERT \|^KILL \|^LANE-FAIL " "$W/supervisor.out" || true
    a=$(grep -n "^ALERT " "$W/supervisor.out" | head -1 | cut -d: -f1)
    k=$(grep -n "^KILL " "$W/supervisor.out" | head -1 | cut -d: -f1)
    if [ -n "$a" ] && [ -n "$k" ] && [ "$a" -lt "$k" ]; then
      echo "ORDER OK: alert at line $a, kill at line $k"
    else
      echo "ORDER WRONG: alert line=${a:-none} kill line=${k:-none}"
    fi
    if kill -0 "$LANE" 2>/dev/null; then echo "LANE STILL ALIVE (wrong)"; else echo "LANE DEAD (right)"; fi
    ;;
  guest-absent)
    grep -n "GUEST-FEED-ABSENT\|LANE-STOP" "$W/supervisor.out" || true
    ;;
  capture-absent)
    grep -n "CAPTURE-READY\|CAPTURE-ABSENT\|LANE-STOP" "$W/supervisor.out" || true
    ;;
esac

kill -TERM "$LANE" 2>/dev/null || true
sleep 0.3
for pat in producer logagent verifier guestfeed; do pkill -f "$pat[.]py.*$W" 2>/dev/null || true; done
exit 0
