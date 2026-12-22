#!/usr/bin/env bash
# scripts/live-publish-loop.sh - the live-log publisher, on a timer of its own.
#
# C19: "Live-log publisher runs on its own timer, independent of boot waits; publishing must not
# stop across flash/reboot into the image." Until now `live_publish` was called from inside the
# pass - at the end of a boot wait, in `vm.sh`'s flash path, once more when the pass ends - so the
# publisher stopped exactly when the lane was waiting, which is the one interval a live feed is
# worth having. The feed's silence across a flash was not the guest's: it was the publisher's.
#
# This loop owns the branch instead. It is started before the pass and stopped after it, it calls
# the same `live_publish` the pass used to call, and it does nothing else, so there is exactly one
# publisher and its cadence is its own. `live_publish` publishes a heartbeat line when no stream
# has grown (LIVE_LOG_HEARTBEAT, 30 s), so a quiet guest no longer looks like a stopped publisher.
#
# One owner is the whole point: two publishers on one branch collide, which is why
# `scripts/live-log.sh` has been running with LIVE_LOG_BRANCH_PUSH=0 since the collision.
#
# usage: live-publish-loop.sh <outdir>
#   stop:  touch <outdir>/live-state/publisher-stop   (or TERM the process)
#   env:   LIVE_PUBLISH_INTERVAL (default 5), LIVE_LOG_HEARTBEAT (default 30, read by lib.sh)
set -uo pipefail

out=${1:?usage: live-publish-loop.sh <outdir>}
here=$(cd "$(dirname "$0")" && pwd)
interval=${LIVE_PUBLISH_INTERVAL:-5}
state="$out/live-state"
stop="$state/publisher-stop"
mkdir -p "$state" 2>/dev/null || true
rm -f "$stop" 2>/dev/null || true

# shellcheck source=scripts/lib.sh
. "$here/lib.sh"

# Ownership marker, read by live_publish: while this file exists the branch has exactly one
# publisher, and the pass's own calls become no-ops instead of colliding with this loop.
printf 'pid=%s started=%s\n' "$$" "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" \
  > "$state/publisher-owns-branch" 2>/dev/null || true
trap 'rm -f "$state/publisher-owns-branch" 2>/dev/null || true; touch "$stop" 2>/dev/null || true; exit 0' TERM INT

echo "live-publish-loop: out=$out interval=${interval}s heartbeat=${LIVE_LOG_HEARTBEAT:-30}s" >&2
tick=0
while [ ! -f "$stop" ]; do
  tick=$((tick + 1))
  # A publish that fails must not end the loop: push_feed records the attempt and its own
  # consecutive-failure rule decides whether the lane halts. The loop's job is to keep trying on
  # its cadence, so the next tick is the retry.
  live_publish "$out" || true
  sleep "$interval"
done
rm -f "$state/publisher-owns-branch" 2>/dev/null || true
echo "live-publish-loop: stopped after $tick tick(s)" >&2
