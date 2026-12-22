#!/bin/sh
# The lane workflow port, proved: switch off (unchanged), switch on (order and fail-closed).
#   sh fixtures/proof_lane_workflow.sh ORIGINAL.yml [PORTED.yml]
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
exec python3 "$HERE/proof_lane_workflow.py" "$@"
