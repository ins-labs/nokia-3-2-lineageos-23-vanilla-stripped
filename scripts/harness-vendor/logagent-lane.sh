#!/usr/bin/env bash
# The lane's log-agent stack, started by the lane workflow when `logagent: on`.
#
# It starts, in order: the eight §15.1 forwarders (each tailing the lane's own capture file),
# the guest console loop for logcat/dmesg/tombstone-anr (this image has no adbd), waits for all
# eight log branches, then hands over by pushing the halt-ready ref ins/halt-ready/<run> with the
# run id and the branch names, and records the push. It then holds the lane to the grader's
# verdict ref: on FAIL, STALLED_PIPE or LOG_BRANCH_STALLED it prints the alert that caused it,
# kills the lane's process group, and exits non-zero.
#
# The handover needs no dispatch call and no dispatch credential: the grader polls
# ins/halt-ready/<run> and its own verdict ref on its own schedule, read-only, and the lane holds
# no key to it. An earlier version of this comment named LOGAGENT_DISPATCH_TARGET, _EVENT and
# _TOKEN; no code ever read them and the lane workflow never supplied them, so they are gone
# rather than left here to be believed.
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
#   LOGAGENT_GRADER_REPO       git URL of that repo, read-only, for the verdict ref
#   LOGAGENT_KILL_PATTERN      optional: pkill -f pattern for a lane that records no process-group id
#   LOGAGENT_EXIT_FILE         optional: where the supervisor writes its exit code, for a step
#                              that cannot wait() on a process it did not start
#
# Exit: 0 the lane ran and the grader's last verdict was PASS; 3 refused to start (named
# reason); 4 a piece never came up (named reason); 5 the verdict halted the lane;
# 6 the lane could not be graded.
set -uo pipefail

# C11: the party this process runs as, written where the lane's check can bind it to the probe.
# The probe runs as the same uid; if these two numbers ever differ, the lane says the separation
# was not proven rather than assuming it.
if [ -n "${LOGAGENT_OUT:-}" ]; then
  # C15: the git identity this agent commits as is part of the record, because the verdict branch
  # is decided by the author and committer on its commits, not by anyone's say-so.
  printf '%s HARNESS-PARTY-AGENT uid=%s user=%s git_name=%s git_email=%s run=%s\n' \
    "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" "$(id -u)" "$(id -un)" \
    "${LOGAGENT_GIT_NAME:-logagent}" "${LOGAGENT_GIT_EMAIL:-logagent@ins-labs.invalid}" \
    "${LOGAGENT_RUN:-unknown}" \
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
