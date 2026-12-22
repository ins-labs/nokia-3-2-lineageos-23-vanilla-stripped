#!/bin/sh
# The lane wiring, proved per case on a local origin.  No lane dispatch, no credential, no push.
#
#   sh fixtures/proof_lane.sh unconfigured   # no grader repo configured -> LANE-STOP, nothing started
#   sh fixtures/proof_lane.sh guest-absent   # no guest lines -> GUEST-FEED-ABSENT, lane stops
#   sh fixtures/proof_lane.sh handover-failed # the halt-ready push is refused -> LANE-STOP, "tried and failed"
#   sh fixtures/proof_lane.sh capture-absent  # a pass stream never starts -> CAPTURE-ABSENT, lane stops
#   sh fixtures/proof_lane.sh loki-absent    # loki has no live path on this lane -> declared absent,
#                                            # recorded with its reason, and the lane runs to handover
#   sh fixtures/proof_lane.sh loki-required  # the same lane with loki required explicitly -> it stops
#   sh fixtures/proof_lane.sh guest-late     # the console appears after the agent starts (the lane's
#                                            # real shape) -> the loop waits, the lane proceeds
#   sh fixtures/proof_lane.sh guest-partial  # dmesg never becomes ready (no boot_completed) -> the
#                                            # lane runs on, the missing source is named in the handover
#   sh fixtures/proof_lane.sh same-party    # owner ins, log agent ins, verdict ins/verdict/<run> in this
#                                            # repo, written by Ins's verifier and read locally
#   sh fixtures/proof_lane.sh guest-never    # no guest line for the whole wait -> GUEST-FEED-ABSENT/FAIL, lane stops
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
  capture-absent) LANE_ARGS="--no-ready heartbeat"; SUP_ARGS="--capture-wait 5" ;;
  loki-absent)  LANE_ARGS="--no-ready loki"; SUP_ARGS="--capture-wait 5 --handover-wait 8 --poll-s 2" ;;
  loki-required) LANE_ARGS="--no-ready loki"; SUP_ARGS="--capture-wait 5 --require-captures actions --require-captures heartbeat --require-captures loki" ;;
  guest-late)   LANE_ARGS="--console-delay 15"; SUP_ARGS="--guest-ready-wait 40 --capture-wait 10 --handover-wait 8 --poll-s 2" ;;
  same-party)   LANE_ARGS=""; SUP_ARGS="--owner-party ins --log-agent-party ins --verdict-ref ins/verdict/lane-same-party --verdict-local --handover-wait 30 --poll-s 2" ;;
  guest-partial) LANE_ARGS="--no-dmesg-ready"; SUP_ARGS="--guest-ready-wait 5 --capture-wait 10 --handover-wait 6 --poll-s 2" ;;
  guest-never)  LANE_ARGS="--console-delay 600"; SUP_ARGS="--guest-ready-wait 4" ;;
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

python3 "$HERE/fixtures/fake_lane.py" --captures "$CAP" --pgid-file "$PGID" \
    --qemu-raw-in "$LOGAGENT_WORK/in/qemu.raw.log" $LANE_ARGS \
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
case "$CASE" in
  same-party)
    # In a real lane the verifier is a later step and the supervisor a background process. Here it
    # runs beside the supervisor, once the handover exists, so the halt path has a verdict to read
    # while it is still holding - which is the order that matters.
    (
      for _ in $(seq 1 120); do
        grep -q "^HANDOVER " "$W/supervisor.out" 2>/dev/null && break; sleep 0.5
      done
      python3 "$HERE/bin/insverifier.py" --work "$LOGAGENT_WORK" --run "$RUN" \
        --verdict-ref "ins/verdict/$RUN" > "$W/insverifier.out" 2>&1
    ) &
    ;;
esac
wait "$SUP"; RC=$?
cat "$W/supervisor.out"
echo "--- supervisor exit=$RC"

case "$CASE" in
  handover-failed)
    grep -n "LANE-STOP\|HANDOVER " "$W/supervisor.out" || true
    ;;
  pending)
    git --git-dir="$W/agent/origin.git" show "ins/halt-ready/$RUN:halt-ready.json" \
        > "$W/halt-ready.json" 2>/dev/null
    python3 - "$W/halt-ready.json" > "$W/decl2.out" 2>&1 <<'DECL2'
import json, sys
doc = json.load(open(sys.argv[1]))
print("branches:", len(doc.get("branches", [])), "missing:", doc.get("missing"))
sys.exit(0 if len(doc.get("branches", [])) == 10 and doc.get("missing") == [] else 1)
DECL2
    cat "$W/decl2.out" | sed 's/^/    /'
    if grep -q 'missing: \[\]' "$W/decl2.out"; then
      echo "CASE OK: an all-ready handover declares every branch and an empty missing"
    else
      echo "CASE FAIL: an all-ready handover did not declare all eight with missing empty"
      exit 1
    fi
    ;;
  clean)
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
body = q.stdout if q.returncode == 0 else "no halt-ready.json on the origin"
print(body)
open(work + "/halt-ready.json", "w").write(body)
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
  guest-late)
    # run 51068963007 stopped here before its first pass ran a second: the console file did not
    # exist yet, the loop failed instantly, and the lane never started. It must wait instead.
    grep -n "GUEST-FEED-WAIT\|GUEST-FEED-READY\|^READY \|^HANDOVER \|LANE-STOP" "$W/supervisor.out" || true
    waited=$(grep -c "^GUEST-FEED GUEST-FEED-WAIT" "$W/supervisor.out" 2>/dev/null); [ -n "$waited" ] || waited=0
    hand=$(grep -c "^HANDOVER .*push=ok" "$W/supervisor.out" 2>/dev/null); [ -n "$hand" ] || hand=0
    stop=$(grep -c "^LANE-STOP" "$W/supervisor.out" 2>/dev/null); [ -n "$stop" ] || stop=0
    # the wait line itself is proved in fixtures/proof_guest_sources.sh case 4 (the supervisor
    # starts the loop only after its forwarders, so a lane-level case cannot place the console
    # after the loop's first poll reliably); what this case proves is the outcome: no stop, a
    # handover pushed, and the lane ending on a named pending verdict
    if [ "$hand" -ge 1 ] && [ "$stop" -eq 0 ] && [ "$RC" -eq 0 ] && grep -q "verdict=empty" "$W/supervisor.out"; then
      echo "CASE OK: the lane ran through with a late console: handover push=ok, pending verdict=empty, no stop (wait lines=$waited)"
    else
      echo "CASE FAIL: wait lines=$waited handover=$hand stops=$stop exit=$RC"
      exit 1
    fi
    ;;
  same-party)
    grep -n "^ASSIGNMENT \|^HANDOVER \|^VERDICT \|^LANE-END \|LANE-STOP" "$W/supervisor.out" | cut -c1-170 || true
    sed 's/^/    /' "$W/insverifier.out" 2>/dev/null || echo "    the verifier wrote nothing"
    echo "--- after the verifier ran:"
    grep -n "^VERDICT \|^LANE-END " "$W/supervisor.out" | cut -c1-170 || true
    asg=$(python3 -c "import json,sys;d=json.load(open(sys.argv[1]));print(d['arm'],d['owner_party'],d['log_agent_party'],d['verdict_ref'],d['verdict_mode'],d['same_party_by_design'])" "$LOGAGENT_WORK/out/assignment.json" 2>&1)
    echo "    assignment: $asg"
    ok=1
    grep -q '^ASSIGNMENT .*arm=same-party .*same_party_by_design=true' "$W/supervisor.out" || ok=0
    grep -q '^VERDICT PASS' "$W/supervisor.out" || ok=0
    grep -q 'LANE-END .*verdicts=1 last=PASS' "$W/supervisor.out" || ok=0
    printf '%s' "$asg" | grep -q "ins ins ins/verdict/$RUN owner-local True" || ok=0
    [ "$RC" -eq 0 ] || ok=0
    if [ "$ok" -eq 1 ]; then
      echo "CASE OK: same-party arm assigns one party, the verifier writes ins/verdict, and the lane reads it locally"
    else
      echo "CASE FAIL: assignment/verdict/read did not line up (exit=$RC)"
      exit 1
    fi
    ;;
  guest-partial)
    grep -n "GUEST-FEED-PARTIAL\|GUEST-FEED-STATE\|^HANDOVER \|LANE-STOP" "$W/supervisor.out" | cut -c1-160 || true
    stop=$(grep -c "^LANE-STOP" "$W/supervisor.out" 2>/dev/null); [ -n "$stop" ] || stop=0
    git --git-dir="$W/agent/origin.git" show "ins/halt-ready/$RUN:halt-ready.json" \
        > "$W/halt-ready.json" 2>/dev/null
    python3 - "$W/halt-ready.json" "$RUN" > "$W/decl.out" 2>&1 <<'DECL'
import json, sys
doc = json.load(open(sys.argv[1]))
run = sys.argv[2]
branches = doc.get("branches", [])
missing = doc.get("missing", [])
problems = []
if f"logs/{run}/dmesg" in branches:
    problems.append("dmesg is declared as a branch although it never became ready")
if [m["source"] for m in missing] != ["dmesg"]:
    problems.append("missing is %r, wanted exactly [dmesg]" % ([m.get("source") for m in missing],))
elif "never read 1" not in missing[0].get("reason", ""):
    problems.append("the reason is not the guest's own words: %r" % (missing[0].get("reason"),))
if doc.get("log_count") != len(branches) - 2:
    problems.append("log_count %r does not match the %d declared log branches"
                    % (doc.get("log_count"), len(branches) - 2))
if not doc.get("guest_captures"):
    problems.append("guest_captures is empty")
print("branches:", len(branches), "missing:", [m["source"] for m in missing])
print("PROBLEMS:", problems or "none")
sys.exit(1 if problems else 0)
DECL
    cat "$W/decl.out" | sed 's/^/    /'
    if [ "$stop" -eq 0 ] && [ "$RC" -eq 0 ] && grep -q 'GUEST-FEED-PARTIAL' "$W/supervisor.out" \
       && grep -q '^PROBLEMS: none' "$W/decl.out"; then
      echo "CASE OK: partial handover declares only the branches that carry a source, names dmesg in missing with the guest's own reason, and does not stop the lane"
    else
      echo "CASE FAIL: stops=$stop exit=$RC"
      exit 1
    fi
    ;;
  guest-never)
    # the forwarders create the capture files they tail, so the loop's "file never appeared"
    # path is rare in a lane; what a lane sees is an empty feed for the whole wait. Both are
    # named and both stop the lane, and neither is a quiet source.
    grep -n "GUEST-FEED-ABSENT\|GUEST-FEED-FAIL\|LANE-STOP" "$W/supervisor.out" | cut -c1-150 || true
    if grep -q 'GUEST-FEED-ABSENT\|GUEST-FEED-FAIL' "$W/supervisor.out" && [ "$RC" -eq 4 ]; then
      echo "CASE OK: a guest feed with no line in it is named (ABSENT or FAIL) and exit 4"
    else
      echo "CASE FAIL: expected a named GUEST-FEED stop and exit 4, got exit=$RC"
      exit 1
    fi
    ;;
  capture-absent)
    # a stream the pass owns and never starts must still stop the lane: that property is what
    # makes the loki declaration below a statement about loki, not a hole in the rule.
    grep -n "CAPTURE-READY\|CAPTURE-ABSENT\|LANE-STOP" "$W/supervisor.out" | cut -c1-160 || true
    if [ "$RC" -eq 4 ] && grep -q 'LANE-STOP reason="a capture stream never became live" missing=heartbeat' "$W/supervisor.out"; then
      echo "CASE OK: a required stream that never starts stops the lane and is named (heartbeat)"
    else
      echo "CASE FAIL: expected exit 4 naming heartbeat, got exit=$RC"
      exit 1
    fi
    ;;
  loki-absent)
    # §15.1 source 8 (loki) cannot be live on this lane: the only writer of loki.feed is
    # scripts/loki-logcat.py, which reads `adb logcat`, and this image has no adbd; the push path
    # needs LOKI_URL/LOKI_USER/LOKI_TOKEN and lane-boot-control.yml configures none. A lane that
    # requires it can only wait 30 minutes and exit 4, which is neither live nor recorded. So the
    # absence is declared and written where the evidence step can carry it, and the lane runs on.
    grep -n "CAPTURE-ABSENT\|CAPTURE-READY\|^HANDOVER \|LANE-STOP" "$W/supervisor.out" | cut -c1-170 || true
    stop=$(grep -c "^LANE-STOP" "$W/supervisor.out" 2>/dev/null); [ -n "$stop" ] || stop=0
    hand=$(grep -c "^HANDOVER .*push=ok" "$W/supervisor.out" 2>/dev/null); [ -n "$hand" ] || hand=0
    rec="$LOGAGENT_WORK/out/capture-absent/loki.txt"
    git --git-dir="$W/agent/origin.git" show "ins/halt-ready/$RUN:halt-ready.json" \
        > "$W/halt-ready.json" 2>/dev/null
    python3 - "$W/halt-ready.json" "$rec" > "$W/loki.out" 2>&1 <<'LOKI'
import json, os, sys
halt, rec = sys.argv[1], sys.argv[2]
problems = []
if not os.path.exists(rec):
    problems.append("no absence record at %s" % rec)
else:
    text = open(rec).read()
    for want in ("loki", "adbd", "LOKI_URL"):
        if want not in text:
            problems.append("the record does not say %r: %r" % (want, text[:200]))
try:
    doc = json.load(open(halt))
except Exception as exc:
    problems.append("the handover record did not parse: %s" % exc)
    doc = {}
absent = [a.get("source") for a in doc.get("capture_absent", [])]
if absent != ["loki"]:
    problems.append("the handover declares capture_absent=%r, wanted ['loki']" % (absent,))
print("capture_absent:", absent)
print("PROBLEMS:", problems or "none")
sys.exit(1 if problems else 0)
LOKI
    cat "$W/loki.out" | sed 's/^/    /'
    if [ "$stop" -eq 0 ] && [ "$hand" -ge 1 ] && [ "$RC" -eq 0 ] \
       && grep -q 'CAPTURE-ABSENT src=loki' "$W/supervisor.out" \
       && grep -q '^PROBLEMS: none' "$W/loki.out"; then
      echo "CASE OK: loki is declared absent with its reason, the record is in the handover, and the lane ran through to a handover push with no stop"
    else
      echo "CASE FAIL: stops=$stop handover=$hand exit=$RC"
      exit 1
    fi
    ;;
  loki-required)
    # the declaration is a statement about loki on this lane, not a deletion of the rule: a lane
    # that names loki explicitly must still refuse to hand over without it.
    grep -n "CAPTURE-ABSENT\|LANE-STOP" "$W/supervisor.out" | cut -c1-160 || true
    if [ "$RC" -eq 4 ] && grep -q 'LANE-STOP reason="a capture stream never became live" missing=loki' "$W/supervisor.out"; then
      echo "CASE OK: a lane that requires loki still stops on it, and names it"
    else
      echo "CASE FAIL: expected exit 4 naming loki when loki is required, got exit=$RC"
      exit 1
    fi
    ;;
esac

kill -TERM "$LANE" 2>/dev/null || true
sleep 0.3
for pat in producer logagent verifier guestfeed; do pkill -f "$pat[.]py.*$W" 2>/dev/null || true; done
exit 0
