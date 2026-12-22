#!/usr/bin/env bash
# resolve-arm.sh - which arm this attempt runs, and where the answer came from.
#
#   usage: resolve-arm.sh <input> <ref-name>
#   prints: "<arm> <source>" on one line
#   exit:   0 resolved, 2 nothing was resolved (a named reason on stderr), 3 the input is invalid
#
# One precedence rule, and it is the whole point of this script:
#
#   1. the dispatch input wins when it is present          -> arm_source=input
#   2. otherwise an experiment branch names its arm        -> arm_source=branch-name
#        lane/exp-cross-* -> cross-party
#        lane/exp-same-*  -> same-party
#   3. a lane/exp-* branch that matches neither pattern STOPS, named. An attempt that runs with an
#      arm nobody chose is worse than an attempt that does not start.
#   4. any other lane/** branch is an ordinary lane and keeps the behaviour it always had:
#      cross-party, recorded as arm_source=branch-default so the record never pretends the arm was
#      chosen. Without this, every ordinary lane branch would stop at the log-agent step, which is
#      a worse failure than the one rule 3 exists to prevent.
set -u   # no pipelines here, so this runs under sh as well as bash

input=${1:-}
ref=${2:-}

case "$input" in
  cross-party|same-party)
    echo "$input input"
    exit 0
    ;;
  "")
    ;;
  *)
    echo "resolve-arm: the arm input is '$input', which is neither cross-party nor same-party" >&2
    exit 3
    ;;
esac

case "$ref" in
  lane/exp-cross-*) echo "cross-party branch-name"; exit 0 ;;
  lane/exp-same-*)  echo "same-party branch-name"; exit 0 ;;
  lane/exp-*)
    echo "resolve-arm: branch '$ref' is an experiment branch and names neither lane/exp-cross-*" \
         "nor lane/exp-same-*, and no arm input was given: nothing resolved" >&2
    exit 2
    ;;
  lane/*)
    echo "cross-party branch-default"
    exit 0
    ;;
  *)
    echo "resolve-arm: ref '$ref' is not a lane branch and no arm input was given" >&2
    exit 2
    ;;
esac
