#!/usr/bin/env bash
# Publish the guest console while the pass is still running.
#
# GitHub only exposes a job's log once the job ends, which left every pass blind for its whole
# 25-30 minute life. This runs beside the pass and publishes two views:
#
#   1. the RAW console tail, pushed to a per-run branch every few seconds - the primary
#      channel, so a live line can be read a couple of seconds after the guest writes it;
#   2. a digest (milestones + the last 20 console lines) PATCHed into a check run on the
#      commit - secondary, convenient, not the channel of record.
#
# A live channel that fails silently is worse than no channel, so every push is verified by
# fetching the branch back and comparing byte counts. If it did not land, this prints a loud
# HARNESS-LIVELOG-FAILED line to the job log, the step summary, and the console file.
#
# The branch is per run (`run-logs/<run_id>`): the shared branch lost pushes whenever several
# runs were live at once, which is exactly when a live view is worth having.
#
# usage: live-log.sh <outdir> <variant>
set -uo pipefail

OUT=${1:?outdir}
VARIANT=${2:-pass}
REPO=${GITHUB_REPOSITORY:-}
SHA=${GITHUB_SHA:-}
TOKEN=${GH_TOKEN:-${GITHUB_TOKEN:-}}
# A few seconds of lag, not a digest interval: the guest writes the line we are waiting for
# (the linker error, odsign's exit) and it should be readable almost as it appears.
INTERVAL=${LIVE_LOG_INTERVAL:-5}
CHECK_EVERY=${LIVE_LOG_CHECK_EVERY:-6}   # 6 x 5s = a 30s digest refresh
RUNID=${GITHUB_RUN_ID:-0}
RUNBRANCH="run-logs/$RUNID"
LOGFILE_REL="logs/$RUNID-$VARIANT.log"
SERIAL="$OUT/serial.log"
MILESTONES="$OUT/milestones.txt"

# The raw console is published from inside the pass now (live_publish in lib.sh), because a
# detached publisher died within seconds in four lanes. This process keeps the check run and,
# unless asked, leaves the branch alone: two publishers on one branch collide.
BRANCH_PUSH=${LIVE_LOG_BRANCH_PUSH:-0}
if [ -z "$REPO" ] || [ -z "$SHA" ] || [ -z "$TOKEN" ]; then
  echo "live-log: no repo/sha/token in the environment; not publishing" >&2
  exit 0
fi

API="https://api.github.com/repos/$REPO"
STATE="$OUT/live-state"
DIR="$STATE/logrepo"
mkdir -p "$STATE" "$OUT"
CHECK_ID=""
OFFSET=0
PUSH_OK=0
PUSHES=0
LAST_VERIFIED=0
LAST_PUSH_TRY=0
LAST_PUSH_DONE=0
BACKOFF=0

api() { # method path [body]
  local method=$1 path=$2 body=${3:-}
  if [ -n "$body" ]; then
    curl -sS -m 15 -X "$method" \
      -H "Authorization: Bearer $TOKEN" -H "Accept: application/vnd.github+json" \
      -H "X-GitHub-Api-Version: 2022-11-28" -d "$body" "$API$path"
  else
    curl -sS -m 15 -X "$method" \
      -H "Authorization: Bearer $TOKEN" -H "Accept: application/vnd.github+json" \
      -H "X-GitHub-Api-Version: 2022-11-28" "$API$path"
  fi
}

# A failure has to be visible where a person is looking: the job log, the run summary, and the
# console file itself (marked as written by the host, so the guest evidence stays honest).
dbg() { echo "$(date -u +%H:%M:%SZ) $*" >> "$OUT/live-log-debug.log"; }

livelog_fail() {
  local reason=$1
  echo "HARNESS-LIVELOG-FAILED $RUNID $reason"
  echo "HARNESS-LIVELOG-FAILED $RUNID $reason" >> "$OUT/live-fail.log"
  if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then
    printf '**HARNESS-LIVELOG-FAILED %s** %s\n\n' "$RUNID" "$reason" >> "$GITHUB_STEP_SUMMARY"
  fi
  printf '\n[host] HARNESS-LIVELOG-FAILED %s %s\n' "$RUNID" "$reason" >> "$SERIAL" 2>/dev/null || true
}

livelog_live() {
  local bytes=$1
  echo "HARNESS-LIVELOG-LIVE $RUNID branch=$RUNBRANCH bytes=$bytes"
  if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then
    printf 'live console: `%s` branch `%s` (%s bytes pushed)\n\n' "$LOGFILE_REL" "$RUNBRANCH" "$bytes" >> "$GITHUB_STEP_SUMMARY"
  fi
  printf '\n[host] HARNESS-LIVELOG-LIVE %s branch=%s file=%s bytes=%s\n' \
    "$RUNID" "$RUNBRANCH" "$LOGFILE_REL" "$bytes" >> "$SERIAL" 2>/dev/null || true
}

create_check() {
  local body id
  body=$(jq -n --arg name "live pass ($VARIANT${VARIANT_LABEL:+ $VARIANT_LABEL})" --arg sha "$SHA" \
    '{name:$name, head_sha:$sha, status:"in_progress",
      output:{title:"pass starting", summary:"the pass has started; the raw console is on branch run-logs/'"$RUNID"'"}}')
  id=$(api POST "/check-runs" "$body" | jq -r '.id // empty')
  if [ -n "$id" ]; then
    CHECK_ID=$id
    echo "$id" > "$STATE/check-id"
    echo "live-log: check run $CHECK_ID" >&2
  else
    echo "live-log: could not create a check run (checks: write missing?)" >&2
  fi
}

summary_text() {
  local last
  last=$(grep -ao '^\[ *[0-9]*\.[0-9]*\]' "$SERIAL" 2>/dev/null | tail -1)
  {
    echo "### pass $VARIANT"
    echo
    echo "raw console: branch \`$RUNBRANCH\`, file \`$LOGFILE_REL\`"
    echo
    echo "guest clock: ${last:-no kernel line yet}"
    echo
    echo '```'
    tail -20 "$SERIAL" 2>/dev/null || echo "no serial output yet"
    echo '```'
    if [ -s "$MILESTONES" ]; then
      echo
      echo "milestones:"
      echo '```'
      tail -12 "$MILESTONES"
      echo '```'
    fi
  }
}

update_check() {
  [ -n "$CHECK_ID" ] || return 0
  local body
  body=$(jq -n --arg title "$VARIANT: $(tail -1 "$MILESTONES" 2>/dev/null || echo running)" \
                 --arg summary "$(summary_text)" \
    '{status:"in_progress", output:{title:$title, summary:$summary}}')
  api PATCH "/check-runs/$CHECK_ID" "$body" >/dev/null 2>&1 || true
}

ensure_repo() {
  [ -d "$DIR/.git" ] && return 0
  local url="https://x-access-token:$TOKEN@github.com/$REPO.git"
  rm -rf "$DIR"
  if ! git clone -q --depth 1 --branch "$RUNBRANCH" "$url" "$DIR" 2>/dev/null; then
    mkdir -p "$DIR"
    git -C "$DIR" init -q
    git -C "$DIR" remote add origin "$url"
    git -C "$DIR" checkout -q -b "$RUNBRANCH"
  fi
  mkdir -p "$DIR/logs"
  if [ ! -f "$DIR/$LOGFILE_REL" ]; then
    {
      echo "# raw guest console, run $RUNID, variant $VARIANT"
      echo "# appended as the guest writes it; timestamps are the guest's own"
    } > "$DIR/$LOGFILE_REL"
    OFFSET=0
  else
    # Resumed after a restart: we cannot know how much of serial.log is already in the branch,
    # so say so and skip what the console holds now instead of writing it twice.
    OFFSET=$(stat -c %s "$SERIAL" 2>/dev/null || echo 0)
    printf '\n[host] live-log resumed; console before this point is in an earlier push\n' >> "$DIR/$LOGFILE_REL"
  fi
}

# Append whatever the guest has written since the last cycle. QEMU writes its `-serial file:`
# chardev as bytes arrive, so this is the same stream the artifact will contain, not a summary.
tail_to_branch() {
  local size
  size=$(stat -c %s "$SERIAL" 2>/dev/null || echo 0)
  [ "$size" -gt "$OFFSET" ] || return 1
  tail -c +$((OFFSET + 1)) "$SERIAL" >> "$DIR/$LOGFILE_REL" 2>/dev/null || return 1
  OFFSET=$size
  return 0
}

push_branch() {
  git -C "$DIR" add -A >/dev/null 2>&1 || { livelog_fail "git add failed"; return 1; }
  if git -C "$DIR" diff --cached --quiet 2>/dev/null; then
    return 0
  fi
  # C2 asks for flush+fsync before the commit. Without this the blob git commits can be a page
  # cache ahead of the disk, and a reader of the branch reads bytes the host has not written.
  sync -f "$DIR/$LOGFILE_REL" 2>/dev/null || sync
  git -C "$DIR" -c user.name="live-log" -c user.email="live-log@users.noreply.github.com" \
    commit -qm "live console: $VARIANT $(date -u '+%H:%M:%SZ')" >/dev/null 2>&1 || true
  # Explicit refspec: a bare `push origin run-logs/<id>` depends on resolving a local ref by
  # that name and silently did nothing in the first per-run attempt, leaving no branch at all.
  local err
  # C2 gives a push 60 s. A push allowed to sit for 45 s inside the loop, plus the commit before it
  # and the tail after it, can push the next one past that on its own: run 51007305295 had one 68 s
  # gap that published 329 bytes, at the QEMU start, with nothing else wrong. The timeout is now
  # short enough that a slow push is retried by the next cycle instead of holding the loop.
  if ! err=$(timeout "${PUSH_TIMEOUT:-20}" git -C "$DIR" push -q origin "HEAD:refs/heads/$RUNBRANCH" 2>&1); then
    livelog_fail "push to $RUNBRANCH failed: $(echo "$err" | tail -1)"
    return 1
  fi
  return 0
}

# Trust nothing: fetch the branch back and compare byte counts. A push that reported success
# but did not land is the exact failure that cost us the channel earlier tonight.
verify_branch() {
  local local_bytes remote_bytes
  local_bytes=$(wc -c < "$DIR/$LOGFILE_REL" 2>/dev/null || echo 0)
  if ! timeout 30 git -C "$DIR" fetch -q origin "+refs/heads/$RUNBRANCH:refs/remotes/origin/$RUNBRANCH" 2>/dev/null; then
    livelog_fail "branch $RUNBRANCH not fetchable after push"
    return 1
  fi
  remote_bytes=$(timeout 30 git -C "$DIR" show "origin/$RUNBRANCH:$LOGFILE_REL" 2>/dev/null | wc -c)
  if [ "${remote_bytes:-0}" -lt "$local_bytes" ]; then
    livelog_fail "branch $RUNBRANCH has $remote_bytes bytes, expected $local_bytes"
    return 1
  fi
  if [ "$remote_bytes" -le "$LAST_VERIFIED" ] && [ "$PUSH_OK" -eq 1 ]; then
    livelog_fail "branch $RUNBRANCH not growing (still $remote_bytes bytes)"
    return 1
  fi
  LAST_VERIFIED=$remote_bytes
  if [ "$PUSH_OK" -eq 0 ]; then
    PUSH_OK=1
    livelog_live "$remote_bytes"
  fi
  echo "live-log: verified $RUNBRANCH at $remote_bytes bytes" >&2
  return 0
}

ensure_repo
create_check
# The branch must exist before the guest writes its first line, so a reader can find the channel
# immediately instead of guessing whether it will appear.
if push_branch; then
  LAST_PUSH_DONE=$(date +%s)
  verify_branch || BACKOFF=15
  LAST_PUSH_TRY=$(date +%s)
else
  BACKOFF=15
  LAST_PUSH_TRY=$(date +%s)
fi
tick=0
while [ ! -f "$STATE/stop" ]; do
  if [ "$BRANCH_PUSH" = "1" ] && tail_to_branch; then
    now=$(date +%s)
    if [ $((now - LAST_PUSH_TRY)) -ge "$BACKOFF" ]; then
      LAST_PUSH_TRY=$now
      if push_branch; then
        BACKOFF=0
        PUSHES=$((PUSHES + 1))
        done_at=$(date +%s)
        if [ "$LAST_PUSH_DONE" -gt 0 ] && [ $((done_at - LAST_PUSH_DONE)) -gt 60 ]; then
          # Not a failure of the channel but a failure of the rule, and the record has to say which:
          # the bytes that landed here sat unpublished past C2's clock.
          printf '%s HARNESS-LIVELOG-LATE push %s landed %ss after the previous one\n' \
            "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" "$PUSHES" "$((done_at - LAST_PUSH_DONE))" >> "$DIR/$LOGFILE_REL"
          dbg "late push #$PUSHES: $((done_at - LAST_PUSH_DONE))s since the last one"
        fi
        LAST_PUSH_DONE=$done_at
        dbg "pushed #$PUSHES, $(wc -c < "$DIR/$LOGFILE_REL") bytes"
      else
        BACKOFF=$((BACKOFF + 15))
        [ "$BACKOFF" -gt 60 ] && BACKOFF=60
        dbg "push failed, backoff $BACKOFF"
      fi
    fi
  fi
  if [ $((tick % CHECK_EVERY)) -eq 0 ]; then
    update_check
  fi
  tick=$((tick + 1))
  sleep "$INTERVAL"
done
if [ "$BRANCH_PUSH" = "1" ]; then tail_to_branch && push_branch && LAST_PUSH_DONE=$(date +%s); verify_branch; fi
update_check
echo "live-log: stopped, branch $RUNBRANCH, $(wc -c < "$DIR/$LOGFILE_REL" 2>/dev/null || echo 0) bytes" >&2
