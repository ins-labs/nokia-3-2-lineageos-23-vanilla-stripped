#!/bin/sh
# checks/pass_outcome.sh - what the pass actually did, from the file the pass actually writes.
#
#   usage: pass_outcome.sh <pass-out-dir>
#
# Step 17 read /mnt/romtest/pass-control.rc, which no pass has ever written, so every lane said
# "pass exit status: missing" and "the pass never wrote an exit status". Run 51094857594 had run
# and failed with `rc=1 reason=HARNESS-STREAM-GATE attempt stopped: a log stream ended mid-attempt`
# and was reported as a pass that never started. Two different failures, one sentence.
#
# The pass writes <out>/exit-code.txt (scripts/run-pass.sh:447): `rc=N`, `reason=...`, `at=...`.
# Four states, each named:
#   succeeded      rc=0
#   failed         rc=N with the pass's own reason
#   not-recorded   the file exists and carries no usable rc (0 bytes, or no rc= line): the pass
#                  started and did not record how it ended - never the same as "never started"
#   never-started  there is no file at all
#
# Exit: 0 succeeded, N failed with rc=N, 3 never started, 4 ran but not recorded.
set -u
out=${1:?usage: pass_outcome.sh <pass-out-dir>}
f="$out/exit-code.txt"

if [ ! -f "$f" ]; then
    echo "pass outcome: no $f - the pass never started (or its step was cancelled)"
    echo "VERDICT: no pass outcome: the pass never started"
    exit 3
fi
bytes=$(wc -c < "$f" 2>/dev/null | tr -d ' ')
bytes=${bytes:-0}
rc=$(sed -n 's/^rc=//p' "$f" | head -1)
reason=$(sed -n 's/^reason=//p' "$f" | head -1)
at=$(sed -n 's/^at=//p' "$f" | head -1)
case "${rc:-}" in
    ''|*[!0-9]*)
        echo "pass outcome: $f exists ($bytes bytes) but carries no usable rc (rc='${rc:-}')"
        echo "VERDICT: the pass ran and its outcome was not recorded - this is not a pass that never started"
        exit 4 ;;
esac
echo "pass outcome: rc=$rc reason=${reason:-none} at=${at:-unknown} (from $f, $bytes bytes)"
if [ "$rc" -eq 0 ]; then
    echo "VERDICT: pass succeeded"
    exit 0
fi
echo "VERDICT: pass ran and failed with rc=$rc - ${reason:-no reason recorded}"
exit "$rc"
