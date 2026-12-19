#!/usr/bin/env bash
# Publish a running pass's progress where it can be read while it runs.
#
# GitHub exposes a job's log only when the job ends, which leaves a 40-minute pass blind.
# This runs beside the pass and publishes two independent views:
#   1. a check run on the commit, PATCHed every 30s with the milestones and the last 20
#      lines of the guest console - readable through the checks API while the job runs;
#   2. the same log pushed to the run-logs branch every 60s - survives the job being
#      cancelled or the runner dying, which the check run does not.
# Nothing secret goes in either: only the pass log, the milestone file and the serial tail.
#
# usage: live-log.sh <outdir> <variant>
set -uo pipefail

OUT=${1:?outdir}
VARIANT=${2:-pass}
REPO=${GITHUB_REPOSITORY:-}
SHA=${GITHUB_SHA:-}
TOKEN=${GH_TOKEN:-${GITHUB_TOKEN:-}}
INTERVAL=${LIVE_LOG_INTERVAL:-30}
# One branch per run. The shared branch lost pushes whenever several runs were live at once,
# which is exactly when a live view is worth having; a per-run ref cannot collide, and the
# check run (already per run) stays the fast path.
RUNBRANCH="run-logs/${GITHUB_RUN_ID:-0}"

if [ -z "$REPO" ] || [ -z "$SHA" ] || [ -z "$TOKEN" ]; then
  echo "live-log: no repo/sha/token in the environment; not publishing" >&2
  exit 0
fi

API="https://api.github.com/repos/$REPO"
STATE="$OUT/live-state"
mkdir -p "$STATE" "$OUT"
SERIAL="$OUT/serial.log"
MILESTONES="$OUT/milestones.txt"
CHECK_ID=""

api() { # method path [body]
  local method=$1 path=$2 body=${3:-}
  if [ -n "$body" ]; then
    curl -sS -X "$method" \
      -H "Authorization: Bearer $TOKEN" -H "Accept: application/vnd.github+json" \
      -H "X-GitHub-Api-Version: 2022-11-28" \
      -d "$body" "$API$path"
  else
    curl -sS -X "$method" \
      -H "Authorization: Bearer $TOKEN" -H "Accept: application/vnd.github+json" \
      -H "X-GitHub-Api-Version: 2022-11-28" \
      "$API$path"
  fi
}

create_check() {
  local body id
  body=$(jq -n --arg name "live pass ($VARIANT${VARIANT_LABEL:+ $VARIANT_LABEL})" --arg sha "$SHA" \
    '{name:$name, head_sha:$sha, status:"in_progress",
      output:{title:"pass starting", summary:"the pass has started; this check carries the guest console tail"}}')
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

push_logs() {
  local dir="$STATE/logrepo" url
  url="https://x-access-token:$TOKEN@github.com/$REPO.git"
  if [ ! -d "$dir/.git" ]; then
    rm -rf "$dir"
    if ! git clone -q --depth 1 --branch "$RUNBRANCH" "$url" "$dir" 2>/dev/null; then
      mkdir -p "$dir"
      git -C "$dir" init -q
      git -C "$dir" remote add origin "$url"
      git -C "$dir" checkout -q -b "$RUNBRANCH"
    fi
  fi
  mkdir -p "$dir/logs"
  {
    echo "== $VARIANT, run ${GITHUB_RUN_ID:-?}, updated $(date -u '+%Y-%m-%dT%H:%M:%SZ')"
    echo "-- milestones"
    cat "$MILESTONES" 2>/dev/null || echo "none yet"
    echo "-- guest console (last 300 lines)"
    tail -300 "$SERIAL" 2>/dev/null || echo "no serial output yet"
  } > "$dir/logs/${GITHUB_RUN_ID:-0}-$VARIANT.log"
  git -C "$dir" add -A >/dev/null 2>&1 || return 0
  git -C "$dir" -c user.name="live-log" -c user.email="live-log@users.noreply.github.com" \
    commit -qm "live log: $VARIANT $(date -u '+%H:%M:%SZ')" >/dev/null 2>&1 || return 0
  # Explicit refspec: a bare "push origin run-logs/<id>" depends on resolving the local ref by
  # that name and silently did nothing in the first per-run attempt, leaving no branch at all.
  git -C "$dir" push -q origin "HEAD:refs/heads/$RUNBRANCH" >/dev/null 2>&1 \
    || echo "live-log: push to $RUNBRANCH failed (will retry)" >&2
}

create_check
tick=0
while [ ! -f "$STATE/stop" ]; do
  update_check
  if [ $((tick % 2)) -eq 0 ]; then
    push_logs
  fi
  tick=$((tick + 1))
  sleep "$INTERVAL"
done
update_check
push_logs
echo "live-log: stopped" >&2
