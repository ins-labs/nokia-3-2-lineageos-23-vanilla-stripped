#!/usr/bin/env bash
# checks/fixtures/proof_grader_verdict.sh - make the lane read the grader's verdict, or say why not.
#
# The defect this proves out of the tree: `grader_blob()` read the verdict with
# `git archive --remote`, which GitHub does not serve over https. So `grader_tip()` returned the
# sha, `grader_blob()` returned None, the caller did `raw = ... or b""`, the verdict parsed as
# absent, and `halt_path()` closed with `HANDOVER-PENDING ... verdict=none` and **exit 0**: a lane
# that was never graded reported success.
#
# Every case here is a real bare repository this script writes and a real `halt_path()` run
# against it, with the grader addressed by URL (so the local-path shortcut is not the thing under
# test) and with a 2 s handover wait. No network, no lane, no QEMU.
#
#   usage: checks/fixtures/proof_grader_verdict.sh
#   exit:  0 when every case behaved, 1 when one did not
set -uo pipefail

here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

fails=0
total=0
report() {  # report <what> <expected> <actual>
  total=$((total + 1))
  if [ "$2" = "$3" ]; then echo "    $1: $3  PASS"
  else echo "    $1: $3 (expected $2)  FAIL"; fails=$((fails + 1)); fi
}
named() {  # named <file> <pattern> <what>
  total=$((total + 1))
  if grep -q -- "$2" "$1"; then echo "    $3  PASS"
  else echo "    $3  FAIL"; echo "      wanted /$2/"; sed 's/^/      | /' "$1" | head -10; fails=$((fails + 1)); fi
}
refuses() {  # refuses <file> <pattern> <what>
  total=$((total + 1))
  if grep -q -- "$2" "$1"; then echo "    $3  FAIL - present where it must not be"; fails=$((fails + 1))
  else echo "    $3  PASS"; fi
}

git_id=(-c user.name=grader -c user.email=grader@moos-labs.invalid)

new_bare() {  # new_bare <name> -> path on stdout
  local d="$work/$1.git"
  git init -q --bare "$d" >/dev/null 2>&1
  echo "$d"
}
push_ref() {  # push_ref <bare> <ref> <verdict.json content | ->   ( "-" = no verdict.json at all)
  local bare=$1 ref=$2 content=$3 wt
  wt=$(mktemp -d "$work/wt.XXXXXX")
  git -C "$wt" init -q
  git -C "$wt" "${git_id[@]}" commit -q --allow-empty -m "grader cycle" >/dev/null 2>&1
  if [ "$content" != "-" ]; then printf '%s' "$content" > "$wt/verdict.json"; fi
  git -C "$wt" add -A >/dev/null 2>&1
  git -C "$wt" "${git_id[@]}" commit -q -m "verdict" >/dev/null 2>&1
  git -C "$wt" push -q "$bare" "HEAD:refs/heads/$ref" >/dev/null 2>&1
}

drive() {  # drive <grader-repo> <run> <wait-s>  -> prints the supervisor's lines, last line RC=<n>
  python3 - "$repo" "$1" "$2" "$3" <<'DRIVE_PY'
import sys, types
repo, grader, run, wait = sys.argv[1], sys.argv[2], sys.argv[3], float(sys.argv[4])
sys.path.insert(0, repo + "/logagent/bin")
import lanesupervisor as L

lines = []
L.say = lambda line: lines.append(line)
a = types.SimpleNamespace(work="/nonexistent", run=run, captures="/nonexistent",
                          console="/nonexistent", grader_repo=grader,
                          handover_wait=wait, poll_s=0.5, lane_pgid_file="",
                          kill_pattern="", cycle_min=1, cycle_max=1, reply_timeout=1,
                          capture=[], guest_ready_wait=1, variant="", owner_repo="",
                          owner_party="ins", log_agent_party="moos", exit_file="",
                          fail_handover=False, verdict_ref="", verdict_local=False)
s = L.Supervisor(a)
s.cfg = {"run": run, "owner_party": "ins", "log_agent_party": "moos"}
killed = []
s.kill_lane = lambda v: killed.append(v)
rc = s.halt_path()
for line in lines:
    print(line)
print("KILLED=%s" % ",".join(killed))
print("RC=%d" % rc)
DRIVE_PY
}

echo "=== the reader the defect came from"
bare=$(new_bare oldreader); push_ref "$bare" "moos/verdict/OLD" '{"verdict": "PASS", "cycle": 1}'
sha=$(git --git-dir="$bare" rev-parse refs/heads/moos/verdict/OLD)
git archive --remote="file://$bare" "$sha" verdict.json >/dev/null 2>&1; arc=$?
report "git archive --remote (what the old code used) exits non-zero" 1 "$([ $arc -ne 0 ] && echo 1 || echo 0)"
echo "    note: this is why the old reader returned None for a public https repo"

echo
echo "=== a PASS the grader wrote is read, and the lane does not halt"
bare=$(new_bare pass); push_ref "$bare" "moos/verdict/R-PASS" '{"verdict": "PASS", "cycle": 7}'
drive "file://$bare" R-PASS 2 > "$work/pass.out" 2>&1
report "halt_path rc" 0 "$(grep -o 'RC=[0-9]*' "$work/pass.out" | cut -d= -f2)"
named "$work/pass.out" '^VERDICT PASS cycle=7 ' "the verdict was read from the ref, over a URL"
named "$work/pass.out" 'LANE-END run=R-PASS handover=recorded verdicts=1 last=PASS' "the lane ends reporting the grader's PASS"
refuses "$work/pass.out" 'LANE-FAIL' "no halt on a PASS"

echo
echo "=== a FAIL the grader wrote halts the lane, and names the verdict"
bare=$(new_bare fail); push_ref "$bare" "moos/verdict/R-FAIL" '{"verdict": "FAIL", "cycle": 9}'
drive "file://$bare" R-FAIL 2 > "$work/fail.out" 2>&1
report "halt_path rc" 5 "$(grep -o 'RC=[0-9]*' "$work/fail.out" | cut -d= -f2)"
named "$work/fail.out" '^LANE-FAIL verdict=FAIL run=R-FAIL' "the halt names the verdict"
named "$work/fail.out" '^KILLED=FAIL' "the lane's process group was killed"

echo
echo "=== a ref that exists and cannot be read is a named failure, not verdict=none"
bare=$(new_bare unreadable); push_ref "$bare" "moos/verdict/R-NOREAD" '-'
drive "file://$bare" R-NOREAD 2 > "$work/noread.out" 2>&1
report "halt_path rc" 6 "$(grep -o 'RC=[0-9]*' "$work/noread.out" | cut -d= -f2)"
named "$work/noread.out" "LANE-STOP reason=\"the grader's verdict ref exists but verdict.json could not be read\"" "the stop names the unreadable verdict"
named "$work/noread.out" 'LANE-END run=R-NOREAD handover=recorded verdict=unreadable' "the end line says unreadable, not none"
refuses "$work/noread.out" 'verdict=none' "an unreadable verdict is not reported as an absent one"
refuses "$work/noread.out" '^HANDOVER-PENDING' "the lane does not wait out the clock on an unreadable verdict"

echo
echo "=== an empty verdict.json is not a pass and not an absent one: it is named empty"
bare=$(new_bare empty); push_ref "$bare" "moos/verdict/R-EMPTY" ''
drive "file://$bare" R-EMPTY 2 > "$work/empty.out" 2>&1
report "halt_path rc" 0 "$(grep -o 'RC=[0-9]*' "$work/empty.out" | cut -d= -f2)"
named "$work/empty.out" 'HANDOVER-PENDING run=R-EMPTY .*verdict=empty' "the pending line says empty, not none"
refuses "$work/empty.out" 'verdict=none' "an empty verdict is never reported as absent"
refuses "$work/empty.out" '^VERDICT ' "an empty document is never read as a verdict"

echo
echo "=== a verdict.json that carries no verdict is a named failure"
bare=$(new_bare unstated); push_ref "$bare" "moos/verdict/R-UNSTATED" '{"cycle": 4, "note": "still grading"}'
drive "file://$bare" R-UNSTATED 2 > "$work/unstated.out" 2>&1
report "halt_path rc" 6 "$(grep -o 'RC=[0-9]*' "$work/unstated.out" | cut -d= -f2)"
named "$work/unstated.out" "carries no verdict" "the stop says the document graded nothing"

echo
echo "=== no ref at all still waits out the handover and records PENDING"
bare=$(new_bare absent); push_ref "$bare" "moos/verdict/OTHER" '{"verdict": "FAIL"}'
drive "file://$bare" R-ABSENT 1 > "$work/absent.out" 2>&1
report "halt_path rc" 0 "$(grep -o 'RC=[0-9]*' "$work/absent.out" | cut -d= -f2)"
named "$work/absent.out" 'HANDOVER-PENDING run=R-ABSENT' "an absent verdict is still reported as pending"

echo
echo "=== a local path still works (the grader checked out beside the lane)"
bare=$(new_bare localpath); push_ref "$bare" "moos/verdict/R-LOCAL" '{"verdict": "LOG_BRANCH_STALLED", "cycle": 2}'
drive "$bare" R-LOCAL 2 > "$work/local.out" 2>&1
report "halt_path rc" 5 "$(grep -o 'RC=[0-9]*' "$work/local.out" | cut -d= -f2)"
named "$work/local.out" '^LANE-FAIL verdict=LOG_BRANCH_STALLED' "the --git-dir path still reads a halt verdict"

echo
if [ "$fails" -eq 0 ]; then echo "PROOF OK: $total checks"; exit 0; fi
echo "PROOF FAIL: $fails of $total checks"; exit 1
