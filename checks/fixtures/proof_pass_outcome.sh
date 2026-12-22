#!/bin/sh
# checks/fixtures/proof_pass_outcome.sh - the four states of a pass outcome, each named.
#
#   sh checks/fixtures/proof_pass_outcome.sh
#
# Run 51094857594 ran and failed with `rc=1 reason=HARNESS-STREAM-GATE ...` and step 17 called it
# "the pass never wrote an exit status". These cases keep the states apart, including the one the
# parent flagged: the file present and empty is its own state, not "never started".
set -u
HERE=$(cd "$(dirname "$0")/.." && pwd)
REPO=$(cd "$HERE/.." && pwd)
S="$HERE/pass_outcome.sh"
W=${W:-/tmp/gsi-pass-outcome-proof}
rm -rf "$W"; mkdir -p "$W"
F=0
ok()  { echo "  CASE OK: $1"; }
bad() { echo "  CASE FAIL: $1"; F=1; }

echo "=== 1. no file at all: never started"
out=$(sh "$S" "$W/none" 2>&1); rc=$?
echo "$out" | sed 's/^/    /'
if [ "$rc" -eq 3 ] && echo "$out" | grep -q "never started"; then ok "no file is named never-started (exit 3)"; else bad "no file gave exit=$rc"; fi

echo "=== 2. the file present and empty: ran, outcome not recorded - not never-started"
mkdir -p "$W/empty"; : > "$W/empty/exit-code.txt"
out=$(sh "$S" "$W/empty" 2>&1); rc=$?
echo "$out" | sed 's/^/    /'
if [ "$rc" -eq 4 ] && echo "$out" | grep -q "not a pass that never started"; then ok "an empty outcome file is its own state (exit 4)"; else bad "empty file gave exit=$rc"; fi

echo "=== 3. the lane's real shape: rc=1 with HARNESS-STREAM-GATE"
mkdir -p "$W/failed"
printf 'rc=1\nreason=HARNESS-STREAM-GATE attempt stopped: a log stream ended mid-attempt\nat=2026-12-22T15:40:12Z\n' > "$W/failed/exit-code.txt"
out=$(sh "$S" "$W/failed" 2>&1); rc=$?
echo "$out" | sed 's/^/    /'
if [ "$rc" -eq 1 ] && echo "$out" | grep -q "rc=1" && echo "$out" | grep -q "HARNESS-STREAM-GATE"; then ok "a failed pass is reported with its rc and its own reason (exit 1)"; else bad "failed pass gave exit=$rc"; fi

echo "=== 4. rc=0: succeeded"
mkdir -p "$W/ok"; printf 'rc=0\nreason=completed without die\nat=2026-12-22T15:00:00Z\n' > "$W/ok/exit-code.txt"
out=$(sh "$S" "$W/ok" 2>&1); rc=$?
echo "$out" | sed 's/^/    /'
if [ "$rc" -eq 0 ] && echo "$out" | grep -q "pass succeeded"; then ok "a successful pass is exit 0"; else bad "rc=0 gave exit=$rc"; fi

echo "=== 5. step 17 goes through the script and no longer reads PASS_RC"
if grep -q 'checks/pass_outcome.sh' "$REPO/.github/workflows/lane-boot-control.yml" \
   && ! grep -q 'rc=$(cat "$PASS_RC"' "$REPO/.github/workflows/lane-boot-control.yml"; then
    ok "step 17 reads the pass's own outcome file through the script"
else
    bad "step 17 still reads PASS_RC"
fi

echo "---"
if [ "$F" -eq 0 ]; then echo "PROOF OK: never-started, not-recorded, failed-with-reason and succeeded are each named"; else echo "PROOF FAILED"; fi
exit "$F"
