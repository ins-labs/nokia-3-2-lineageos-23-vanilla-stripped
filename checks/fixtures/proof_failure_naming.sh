#!/usr/bin/env bash
# checks/fixtures/proof_failure_naming.sh - make the lane's own artifacts name the failure.
#
# Two defects were carried out of run 51033133420 into the next lane, and both are the same shape:
# an artifact said something that was not the truth about the run.
#
#   1. exit-code.txt said `rc=1` `reason=completed without die` while results.json named the
#      assertion that failed - `[fail] boot_to_sys_boot_completed: sys.boot_completed never became
#      1`. A reader had to open the log tail to learn what the artifact existed to say.
#   2. win-evidence.txt said `pixel_check=pass detail=... reason=clean-page` while the window line
#      said `HARNESS-WIN-WINDOW attempt=18 state=missing component=none` and the focus line said
#      the launcher was focused. That is a pixel verdict about whatever frame was grabbed, read as
#      a verdict about Settings.
#
# Both decisions are made in scripts/run-pass.sh, so this proof takes the two functions out of
# that file as it is written (sed, not a copy) and drives them over lane directories this script
# writes. No lane, no QEMU, no runner: the same directory decides the same way anywhere.
#
#   usage: checks/fixtures/proof_failure_naming.sh
#   exit:  0 when every case behaved, 1 when one did not
set -uo pipefail

here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
rp="$repo/scripts/run-pass.sh"
verdict_check="$repo/checks/check_verdict.py"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

fails=0
total=0

report() {  # report <name> <expected exit> <actual exit>
  total=$((total + 1))
  if [ "$2" -eq "$3" ]; then echo "    exit: $3 (expected $2)  PASS"
  else echo "    exit: $3 (expected $2)  FAIL"; fails=$((fails + 1)); fi
}
named() {  # named <file> <pattern> <what>
  total=$((total + 1))
  if grep -q -- "$2" "$1"; then echo "    $3  PASS"
  else echo "    $3  FAIL"; echo "      wanted /$2/ in $1"; sed 's/^/      | /' "$1" 2>/dev/null | head -8; fails=$((fails + 1)); fi
}
refuses() {  # refuses <file> <pattern> <what>
  total=$((total + 1))
  if grep -q -- "$2" "$1"; then echo "    $3  FAIL - present where it must not be"; fails=$((fails + 1))
  else echo "    $3  PASS"; fi
}

# the two decisions, exactly as run-pass.sh writes them
{
  echo 'set -uo pipefail'
  echo 'write_verdict() { :; }'      # the document writer has its own proof (proof_verdict_writer)
  sed -n '/^write_exit_code() {/,/^}/p' "$rp"
  sed -n '/^win_evidence() {/,/^}/p' "$rp"
} > "$work/fns.sh"

for fn in write_exit_code win_evidence; do
  total=$((total + 1))
  if grep -q "^$fn() {" "$work/fns.sh"; then echo "extracted $fn from scripts/run-pass.sh  PASS"
  else echo "extracted $fn from scripts/run-pass.sh  FAIL"; fails=$((fails + 1)); fi
done

exit_case() {  # exit_case <dir> <rc> <die_reason>
  ( OUT="$1" DIE_REASON="$3"; . "$work/fns.sh"; write_exit_code "$2" )
}
win_case() {  # win_case <dir>
  ( . "$work/fns.sh"; CAPTURE_RC=0; win_evidence "$1" )
}

# The record the tests stage writes when the property assertion fails - the shape tests.py's
# record() produces, with the note lane-7 carried.
results_fail() {  # results_fail <dir>
  mkdir -p "$1"
  cat > "$1/results.json" <<'JSON'
{
  "variant": "control",
  "tests": [
    {"name": "adb_reachable", "status": "pass", "detail": {"seconds": 3.1}},
    {"name": "boot_to_sys_boot_completed", "status": "fail",
     "detail": {"note": "sys.boot_completed never became 1", "seconds": 900.0}}
  ],
  "passed": false
}
JSON
}

echo
echo "=== exit-code.txt names the failing assertion (defect 1)"
d="$work/a"; results_fail "$d"; printf 'pass-end\t1\t240.0\n' > "$d/phases.txt"
exit_case "$d" 1 ""
echo "--- case: tests stage failed, no DIE_REASON"
named "$d/exit-code.txt" '^rc=1$' "rc is the pass's own code"
named "$d/exit-code.txt" 'reason=tests: boot_to_sys_boot_completed failed: sys.boot_completed never became 1' "reason names the assertion and its note"
refuses "$d/exit-code.txt" 'reason=completed without die' "no longer says only 'completed without die'"
named "$d/phases.txt" 'pass-end' "the phase marks are untouched"

echo "--- case: a DIE_REASON is the pass's own account and is never replaced"
d="$work/b"; results_fail "$d"
exit_case "$d" 1 "timeout in stage tests after 9600s"
named "$d/exit-code.txt" 'reason=timeout in stage tests after 9600s' "the die reason stands verbatim"

echo "--- case: a clean exit keeps the wording it always had"
d="$work/c"; results_fail "$d"
exit_case "$d" 0 ""
named "$d/exit-code.txt" 'reason=completed without die' "rc=0 is not turned into a failure"

echo "--- case: no record to read, so nothing is invented"
d="$work/d"; mkdir -p "$d"
exit_case "$d" 1 ""
named "$d/exit-code.txt" 'reason=completed without die' "falls back rather than guessing"

echo "--- case: the longer reason does not break the verdict check (phase marks)"
d="$work/e"; cp -a "$here/verdict/pass-control" "$d"
reason='tests: boot_to_sys_boot_completed failed: sys.boot_completed never became 1'
printf 'rc=1\nreason=%s\nat=2026-12-22T13:11:28Z\n' "$reason" > "$d/exit-code.txt"
python3 - "$d/verdict.json" "$reason" <<'PY'
import json, sys
p, reason = sys.argv[1], sys.argv[2]
doc = json.load(open(p))
doc["verdict"] = "FAIL"          # a pass that did not exit 0 has not passed
doc["rc"] = 1
doc["reason"] = reason
json.dump(doc, open(p, "w"), indent=2)
PY
out=$(python3 "$verdict_check" "$d" 2>&1); rc=$?
echo "$out" | sed 's/^/    /' | tail -4
report verdict-check 0 "$rc"

echo
echo "=== pixel_check refuses a pass on a window that was never found (defect 2)"
# the lines lane-7 actually wrote, verbatim
lane7_window='2026-12-22T12:59:14Z HARNESS-WIN-WINDOW attempt=18 state=missing component=none'
lane7_focus='2026-12-22T12:59:15Z HARNESS-WIN-FOCUS mCurrentFocus=Window{6c749db u0 com.android.launcher3/com.android.launcher3.uioverrides.QuickstepLauncher}'
lane7_pixel='2026-12-22T12:59:20Z win-png-pixels rc=0 verdict=pass reason=clean-page'
found_window='2026-12-22T13:04:02Z HARNESS-WIN-WINDOW attempt=3 state=found component=com.android.settings/.Settings'

echo "--- case: window_state=missing with a clean pixel verdict is a FAIL, by name"
d="$work/f"; mkdir -p "$d"
printf '%s\n%s\n' "$lane7_window" "$lane7_focus" > "$d/serial.log"
printf '%s\n' "$lane7_pixel" > "$d/milestones.txt"
win_case "$d"
named "$d/win-evidence.txt" '^pixel_check=fail detail=window_state=missing' "pixel_check is a fail naming the missing window"
named "$d/win-evidence.txt" 'state=missing component=none' "the window line it refused is quoted"
refuses "$d/win-evidence.txt" '^pixel_check=pass' "no pass on that frame"

echo "--- case: a real window with a clean pixel verdict still passes"
d="$work/g"; mkdir -p "$d"
printf '%s\n' "$found_window" > "$d/serial.log"
printf '%s\n' "$lane7_pixel" > "$d/milestones.txt"
win_case "$d"
named "$d/win-evidence.txt" '^pixel_check=pass' "unchanged for a window that was found"

echo "--- case: a pixel verdict with no window line at all is a FAIL, by name"
d="$work/h"; mkdir -p "$d"
printf '2026-12-22T13:00:00Z HARNESS-WIN-PNG png=/mnt/romtest/out-control/hostshare/guest-settings.png\n' > "$d/serial.log"
printf '%s\n' "$lane7_pixel" > "$d/milestones.txt"
win_case "$d"
named "$d/win-evidence.txt" '^pixel_check=fail detail=no-window-line' "pixel_check is a fail naming the absent window line"

echo "--- case: no pixel verdict stays absent, not fail"
d="$work/i"; mkdir -p "$d"
printf '%s\n' "$found_window" > "$d/serial.log"
win_case "$d"
named "$d/win-evidence.txt" '^pixel_check=absent' "absent is still absent"

echo "--- case: a pixel checker that never ran is still a fail (rc=4), on a found window"
d="$work/j"; mkdir -p "$d"
printf '%s\n' "$found_window" > "$d/serial.log"
printf '2026-12-22T13:04:10Z win-png-pixels rc=4 verdict=absent reason=checker-not-installed\n' > "$d/milestones.txt"
win_case "$d"
named "$d/win-evidence.txt" '^pixel_check=fail' "rc=4 is not a pass"

echo
if [ "$fails" -eq 0 ]; then echo "PROOF OK: $total checks"; exit 0; fi
echo "PROOF FAIL: $fails of $total checks"; exit 1
