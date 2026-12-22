#!/bin/sh
# The evidence copy, proved on the workflow's own text: the block that carries the log agent's
# record into evidence/lane-<run>/ is extracted from .github/workflows/lane-boot-control.yml and
# run in four states. In every one of them the step must succeed - an evidence step that dies
# because there was nothing to copy hides the very run it is recording.
#
#   present            the file is copied, byte for byte
#   absent, switch on  the evidence says so, with the path it looked for
#   absent, switch off nothing is added: a switch-off lane's evidence is unchanged
#   unwritable target  the copy fails, the step still succeeds and says the evidence carries none
#
# usage: sh fixtures/proof_evidence_copy.sh [workflow.yml]
set -u
HERE=$(cd "$(dirname "$0")/.." && pwd)
REPO=$(cd "$HERE/.." && pwd)
WF=${1:-$REPO/.github/workflows/lane-boot-control.yml}
W=${WORK:-/tmp/gsi-evidence-copy-proof}
[ -f "$WF" ] || { echo "no workflow at $WF"; exit 2; }

rm -rf "$W"; mkdir -p "$W"
BLOCK="$W/block.sh"
# the block starts at its marker comment and ends at the closing fi at the same indentation
awk '/^          # The log agent.s own record/ {f=1}
     f { line=$0; sub(/^          /, "", line); print line; if (line == "fi") exit }' "$WF" > "$BLOCK"
[ -s "$BLOCK" ] || { echo "the copy block is not in $WF"; exit 2; }
if [ "$(wc -l < "$BLOCK")" -gt 40 ]; then
  echo "the extracted block is $(wc -l < "$BLOCK") lines: the end of it was not found, refusing"; exit 2
fi
echo "=== the block, as it sits in the workflow ($(wc -l < "$BLOCK") lines)"
sed 's/^/    /' "$BLOCK"

fails=0
run_case() {                                    # name, switch, setup-fn, then assertions
  name=$1; sw=$2
  dir="$W/$name"; mkdir -p "$dir/rom" "$dir/dst"
  ROM_WORK="$dir/rom"; dst="$dir/dst"
  eval "setup_$name"
  HARNESS_LOGAGENT="$sw" ROM_WORK="$ROM_WORK" dst="$dst" sh -c ". '$BLOCK'" > "$dir/out" 2>&1
  rc=$?
  echo "--- $name: exit $rc"
  sed 's/^/    /' "$dir/out"
  if [ "$rc" -ne 0 ]; then echo "    STEP FAILED (wrong: the copy must never fail the step)"; fails=$((fails+1)); fi
}

setup_present()   { printf 'LANE-START run=1\nLANE-STOP reason="proof"\n' > "$dir/rom/logagent-lane.out"; }
setup_absent_on() { :; }
setup_absent_off(){ :; }
setup_unwritable(){ printf 'x\n' > "$dir/rom/logagent-lane.out"; chmod 500 "$dir/dst"; }

run_case present on
if [ -f "$W/present/dst/logagent-lane.out" ] \
   && cmp -s "$W/present/rom/logagent-lane.out" "$W/present/dst/logagent-lane.out"; then
  echo "    copied byte for byte"
else echo "    NOT COPIED (wrong)"; fails=$((fails+1)); fi

run_case absent_on on
if grep -q "absent, looked for $W/absent_on/rom/logagent-lane.out" "$W/absent_on/dst/logagent-lane.absent.txt" 2>/dev/null; then
  echo "    the absence is in the evidence, with the path looked for"
else echo "    NO ABSENCE RECORD (wrong)"; fails=$((fails+1)); fi

run_case absent_off ""
if [ -z "$(ls -A "$W/absent_off/dst" 2>/dev/null)" ]; then
  echo "    switch off: nothing added to the evidence"
else echo "    SOMETHING WAS ADDED WITH THE SWITCH OFF (wrong): $(ls -A "$W/absent_off/dst")"; fails=$((fails+1)); fi

run_case unwritable on
chmod 700 "$W/unwritable/dst"
if grep -q "could not be copied" "$W/unwritable/out"; then
  echo "    the failed copy is reported and the step still succeeds"
else echo "    THE FAILED COPY WAS NOT REPORTED (wrong)"; fails=$((fails+1)); fi

echo
if [ "$fails" -eq 0 ]; then echo "ALL CHECKS PASSED"; exit 0; fi
echo "$fails CHECK(S) FAILED"; exit 1
