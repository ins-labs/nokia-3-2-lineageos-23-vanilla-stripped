#!/usr/bin/env bash
# checks/fixtures/proof_verdict_writer.sh - make CHK-VERDICT-WRITER refuse, one way at a time.
#
# C15 is "Verdict branch sole writer log agent; owner write = FAIL". Each case below is a lane
# directory holding the verdict branch's capture (as checks/capture_verdict_branch.sh writes it),
# the log agent's own identity line and C11's assignment: the lane at uid 1000, the agent at 1001.
# The two cases that matter name the writer: an owner-authored commit and an owner-committed one.
#
#   usage: checks/fixtures/proof_verdict_writer.sh
#   exit:  0 when every case behaved, 1 when one did not
set -uo pipefail

here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
check="$repo/checks/check_verdict_writer.py"
cases="$here/verdict-writer"

fails=0
total=0

run_case() { # dir want_rc want_code want_text
  local dir=$1 want_rc=$2 want_code=$3 want_text=${4:-} out rc
  total=$((total + 1))
  echo "--- $(basename "$dir")"
  out=$(python3 "$check" "$dir" 2>&1)
  rc=$?
  printf '%s\n' "$out" | sed 's/^/    /'
  if [ "$rc" != "$want_rc" ]; then
    echo "    PROOF FAIL: exit $rc, wanted $want_rc"; fails=$((fails + 1)); return
  fi
  if [ "$want_code" != "-" ] && ! grep -q "FATAL CHK-VERDICT-WRITER $want_code" <<<"$out"; then
    echo "    PROOF FAIL: no FATAL CHK-VERDICT-WRITER $want_code in the output"; fails=$((fails + 1)); return
  fi
  if [ -n "$want_text" ] && ! grep -qF "$want_text" <<<"$out"; then
    echo "    PROOF FAIL: the refusal does not name '$want_text'"; fails=$((fails + 1)); return
  fi
  echo "    PROOF OK: exit $rc ${want_code}"
}

run_case "$cases/ok"              0 -
run_case "$cases/missing"         2 VERDICT-BRANCH-NOT-RECORDED
run_case "$cases/no-identity"     2 WRITER-IDENTITY-MISSING
run_case "$cases/no-assignment"   2 WRITER-NO-ASSIGNMENT
run_case "$cases/same-party"      1 WRITER-SAME-PARTY
run_case "$cases/owner-wrote"     1 WRITER-NOT-LOG-AGENT "was authored by runner <runner@github.invalid>"
run_case "$cases/owner-wrote"     1 WRITER-NOT-LOG-AGENT "verdicts/51023913575:dddddddddddd"
run_case "$cases/committer-owner" 1 WRITER-NOT-LOG-AGENT "was committed by runner <runner@github.invalid>"

echo
if [ "$fails" -eq 0 ]; then echo "proof: $total/$total cases behaved"; exit 0; fi
echo "proof: $fails of $total cases misbehaved"
exit 1
