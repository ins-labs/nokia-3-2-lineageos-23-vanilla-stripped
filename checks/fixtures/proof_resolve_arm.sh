#!/usr/bin/env bash
# checks/fixtures/proof_resolve_arm.sh - make resolve-arm.sh decide, and refuse, on purpose.
#
# The experiment's ten attempts differ in one thing: the arm. With no dispatch API reachable, the
# arm comes from the branch name - so the derivation is the variable, and a wrong derivation makes
# all ten measurements meaningless. One precedence rule (input wins, branch name only when the
# input is absent), and an experiment branch that names no arm stops instead of running one nobody
# chose.
#
#   usage: checks/fixtures/proof_resolve_arm.sh
#   exit:  0 when every case behaved, 1 when one did not
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
resolver="$repo/logagent/bin/resolve-arm.sh"
fails=0; total=0

case_run() { # input ref want_rc want_out want_err
  local input=$1 ref=$2 want_rc=$3 want_out=$4 want_err=$5 out rc
  total=$((total + 1))
  out=$(sh "$resolver" "$input" "$ref" 2>&1); rc=$?
  if [ "$rc" != "$want_rc" ]; then
    echo "    input='$input' ref='$ref': exit $rc, wanted $want_rc  FAIL"; fails=$((fails + 1)); return
  fi
  if [ -n "$want_out" ] && [ "$out" != "$want_out" ]; then
    echo "    input='$input' ref='$ref': '$out', wanted '$want_out'  FAIL"; fails=$((fails + 1)); return
  fi
  if [ -n "$want_err" ] && ! grep -q "$want_err" <<<"$out"; then
    echo "    input='$input' ref='$ref': no /$want_err/  FAIL"; fails=$((fails + 1)); return
  fi
  echo "    input='${input:-<none>}' ref='${ref:-<none>}' -> $rc ${out:-}  PASS"
}

case_run ""                  "lane/exp-cross-1" "0" "cross-party branch-name" ""
case_run ""                  "lane/exp-same-3"  "0" "same-party branch-name"  ""
case_run "same-party"        "lane/exp-cross-2" "0" "same-party input"        ""
case_run "cross-party"       "lane/exp-same-1"  "0" "cross-party input"       ""
case_run ""                  "lane/boot-control-arm64-11" "0" "cross-party branch-default" ""
case_run ""                  "lane/exp-weird-1" "2" "" "names neither lane/exp-cross-\* nor lane/exp-same-\*"
case_run "bogus"             "lane/exp-cross-1" "3" "" "neither cross-party nor same-party"
case_run ""                  "refs/heads/main"  "2" "" "is not a lane branch"

echo
if [ "$fails" -eq 0 ]; then echo "PROOF OK: $total checks"; exit 0; fi
echo "PROOF FAIL: $fails of $total checks"; exit 1
