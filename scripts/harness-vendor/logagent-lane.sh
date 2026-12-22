#!/usr/bin/env bash
# The lane's log-agent stack, started by the lane workflow when `logagent: on`.
#
# It starts, in order: the eight §15.1 forwarders (each tailing the lane's own capture file),
# the guest console loop for logcat/dmesg/tombstone-anr (this image has no adbd), waits for all
# eight log branches, then hands grading to the other party's repo with one
# repository_dispatch and records its id. It then holds the lane to the grader's verdict ref:
# on FAIL, STALLED_PIPE or LOG_BRANCH_STALLED it prints the alert that caused it, kills the
# lane's process group, and exits non-zero.
#
# It never runs the verifier and never writes moos/ack or moos/verdict: grading belongs to the
# other party (Moos, 2026-12-22, shape (c)). It never falls back to the owner's GITHUB_TOKEN.
#
# Environment (required when logagent is on):
#   LOGAGENT_WORK              the log-agent work dir (refs, logs/<run>)
#   LOGAGENT_RUN               the run id; unique per lane
#   LOGAGENT_CAPTURES          the captures dir the forwarders tail
#   LOGAGENT_CONSOLE           the guest console file the pass writes (serial.log)
#   LOGAGENT_LANE_PGID         the file the lane writes its own process-group id into
#   LOGAGENT_DISPATCH_TARGET   owner/name of the repo that runs the grader
#   LOGAGENT_DISPATCH_EVENT    the repository_dispatch event_type the grader listens for
#   LOGAGENT_DISPATCH_TOKEN    the credential the dispatch itself needs (nothing else)
#   LOGAGENT_GRADER_REPO       git URL of that repo, read-only, for the verdict ref
#
# Exit: 0 the lane ran and the grader's last verdict was PASS; 3 refused to start (named
# reason); 4 a piece never came up (named reason); 5 the verdict halted the lane;
# 6 the lane could not be graded.
set -uo pipefail

# C11: the party this process runs as, written where the lane's check can bind it to the probe.
# The probe runs as the same uid; if these two numbers ever differ, the lane says the separation
# was not proven rather than assuming it.
if [ -n "${LOGAGENT_OUT:-}" ]; then
  printf '%s HARNESS-PARTY-AGENT uid=%s user=%s run=%s\n' \
    "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" "$(id -u)" "$(id -un)" "${LOGAGENT_RUN:-unknown}" \
    > "$LOGAGENT_OUT/party-agent.txt" 2>/dev/null || true
fi


HERE=$(cd "$(dirname "$0")/../.." && pwd)
SUP="$HERE/logagent/bin/lanesupervisor.py"

missing=""
for v in LOGAGENT_WORK LOGAGENT_RUN LOGAGENT_CAPTURES LOGAGENT_CONSOLE LOGAGENT_LANE_PGID; do
  eval "val=\${$v:-}"
  [ -n "$val" ] || missing="$missing $v"
done
if [ -n "$missing" ]; then
  echo "LANE-STOP reason=\"logagent is on but these are unset:$missing\" note=\"nothing was started\""
  exit 3
fi

if [ ! -f "$SUP" ]; then
  echo "LANE-STOP reason=\"$SUP is missing; this branch does not carry the log agent\""
  exit 3
fi

exec python3 "$SUP" \
  --work "$LOGAGENT_WORK" \
  --run "$LOGAGENT_RUN" \
  --captures "$LOGAGENT_CAPTURES" \
  --console "$LOGAGENT_CONSOLE" \
  --lane-pgid-file "$LOGAGENT_LANE_PGID" \
  "$@"
