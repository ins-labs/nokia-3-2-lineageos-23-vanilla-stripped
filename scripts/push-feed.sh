#!/usr/bin/env bash
# C4: "Single missed push = INFRA_FAIL, halt only second consecutive". The lane publishes its feed
# branch every interval; when that push fails once the pass keeps running and the failure is
# recorded as an INFRA_FAIL, and a second failure in a row halts the pass, because a lane that
# cannot publish has no live record of itself.
#
# The record is live-push.log, the file the publisher already writes:
#   <utc> pushed console=<n> logcat=<n> host=<n> bytes
#   <utc> HARNESS-LIVELOG-FAILED <run> push rejected or timed out
#   <utc> HARNESS-PUSH-INFRA-FAIL <run> miss=1 consecutive=1 rule=C4 action=continue push=feed-branch
#   <utc> HARNESS-PUSH-HALT <run> miss=2 consecutive=2 rule=C4 action=halt push=feed-branch
# and, on the halt, live-state/push-halt for the pass's watcher. Each classified line says on its
# own whether the pass went on or stopped, so a reader who was not there does not have to count.
#
# This is not the Loki push (B15): that is the guest logcat shipper, its record is loki-push.log
# and its marker is live-state/loki-halt. The two markers are read separately and a pass that has
# both says both.
#
# usage (sourced): push_feed <outdir> <repo-dir> <branch> [detail]
push_feed() {
  local out=$1 dir=$2 br=$3 detail=${4:-bytes} stamp misses state run
  run=${GITHUB_RUN_ID:-local}
  state="$out/live-state/push-misses"
  mkdir -p "$out/live-state" 2>/dev/null || true
  stamp=$(date -u '+%Y-%m-%dT%H:%M:%SZ')
  if timeout 45 git -C "$dir" push -q origin "HEAD:refs/heads/$br" >/dev/null 2>>"$out/live-push.log"; then
    printf '%s pushed %s\n' "$stamp" "$detail" >> "$out/live-push.log"
    printf '0\n' > "$state" 2>/dev/null || true
    return 0
  fi
  misses=$(( $(cat "$state" 2>/dev/null || echo 0) + 1 ))
  printf '%s\n' "$misses" > "$state" 2>/dev/null || true
  printf '%s HARNESS-LIVELOG-FAILED %s push rejected or timed out\n' "$stamp" "$run" >> "$out/live-push.log"
  if [ "$misses" -le 1 ]; then
    printf '%s HARNESS-PUSH-INFRA-FAIL %s miss=1 consecutive=1 rule=C4 action=continue push=feed-branch\n' \
      "$stamp" "$run" >> "$out/live-push.log"
  else
    printf '%s HARNESS-PUSH-HALT %s miss=%s consecutive=%s rule=C4 action=halt push=feed-branch\n' \
      "$stamp" "$run" "$misses" "$misses" >> "$out/live-push.log"
    printf '%s push=feed-branch misses=%s: the feed push failed %s times in a row, so the lane has no live record of itself\n' \
      "$stamp" "$misses" "$misses" > "$out/live-state/push-halt"
  fi
  return 0
}
