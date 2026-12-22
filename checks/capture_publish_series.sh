#!/usr/bin/env bash
# checks/capture_publish_series.sh - one lane's publisher, as a series.
#
# C19 is about when the publisher ran, not about what it published, so the capture is the two
# files the lane already writes, merged into one ordered shape and nothing else:
#
#   $out/live-push.log     <utc> pushed <detail>            a publication that landed
#                          <utc> HARNESS-LIVELOG-FAILED ...  a push that did not
#                          <utc> HARNESS-PUSH-INFRA-FAIL ...
#                          <utc> HARNESS-PUSH-HALT ...
#   $out/milestones.txt    <utc> <name> [detail]            what the pass was doing
#
# Output, one row per line:
#
#   # publisher-series capture: out=<dir> run=<run>
#   # columns: utc kind detail
#   <utc> PUBLISH console=<n> logcat=<n> host=<n>
#   <utc> MISS HARNESS-LIVELOG-FAILED
#   <utc> MILESTONE flashed_image
#
# A line the capture does not recognise is emitted as UNKNOWN and the check refuses it: a capture
# that drops what it does not understand reports on a log it did not read.
#
# usage: checks/capture_publish_series.sh <outdir>
set -uo pipefail

out=${1:?usage: capture_publish_series.sh <outdir>}
push="$out/live-push.log"
ms="$out/milestones.txt"

printf '# publisher-series capture: out=%s run=%s\n' "$out" "${GITHUB_RUN_ID:-unknown}"
printf '# columns: utc kind detail\n'

if [ -s "$push" ]; then
  awk '{
         ts = $1; kind = $2; rest = ""
         for (i = 3; i <= NF; i++) rest = rest (i > 3 ? " " : "") $i
         if (kind == "pushed")
           print ts " PUBLISH " rest
         else if (kind == "HARNESS-LIVELOG-FAILED" || kind == "HARNESS-PUSH-INFRA-FAIL" \
                  || kind == "HARNESS-PUSH-HALT")
           print ts " MISS " kind
         else
           print ts " UNKNOWN " kind
       }' "$push"
fi

if [ -s "$ms" ]; then
  awk 'NF >= 2 { print $1 " MILESTONE " $2 }' "$ms"
fi
