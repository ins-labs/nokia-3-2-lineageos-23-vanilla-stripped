#!/bin/sh
# checks/run_publisher_series.sh - the publisher series capture, with its two streams kept apart.
#
#   usage: run_publisher_series.sh <outdir> <series-file> <stderr-file>
#
# Step 13 ran `capture_publish_series.sh "$out" > publisher-series.txt 2>&1`. Git writes its push
# failures to stderr - `! UNKNOWN [remote ...]` - so those lines landed in the series file, and
# check_publisher_timer.py, which refuses every row it does not recognise on purpose, reported
# CAPTURE-MALFORMED on every lane: 110 such rows on 51094857594, 176 on 51089708683. C19 was
# therefore never measured on any lane.
#
# The fix is here and not in the parser: the series file gets stdout only, stderr gets its own
# file so the git lines are still kept for a reader, and the check stays strict. Loosening the
# check to skip rows it does not understand would hide the next real breakage the same way.
set -u
out=${1:?usage: run_publisher_series.sh <outdir> <series-file> <stderr-file>}
series=${2:?usage: run_publisher_series.sh <outdir> <series-file> <stderr-file>}
err=${3:?usage: run_publisher_series.sh <outdir> <series-file> <stderr-file>}
producer=${PRODUCER:-$(dirname "$0")/capture_publish_series.sh}
bash "$producer" "$out" > "$series" 2> "$err" || true
