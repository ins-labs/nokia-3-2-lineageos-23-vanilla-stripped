#!/usr/bin/env bash
# checks/fixtures/tip-advance/make_capture.sh - build one feed branch and capture it, for CHK-TIP-ADVANCE.
#
# The check reads a capture, and the capture reads a git branch, so a case is a real branch: this
# script builds a throwaway repository whose commits are the pushes C2 talks about, with the
# committer times set so a gap is a gap, then runs checks/capture_tips.sh over it. Both halves are
# exercised on every case: a capture that stopped reading would fail the cases that expect a
# refusal just as loudly as a check that stopped deciding.
#
#   usage: checks/fixtures/tip-advance/make_capture.sh <dir> <case>
#
# Cases: pass-control, gap-too-long, big-jump, big-jump-on-time, quiet-gap, not-append-only,
# chain-broken, clock-backwards, single-commit, empty-branch.
#
# big-jump is lane-7's own shape: 720 s with nothing published, then 2.9 MB in one push. Under C2
# the size bound came due as soon as 64 KiB had accumulated, long before the 720 s were up, so that
# push was owed and the feed was silent while it had one.
set -uo pipefail

here=$(cd "$(dirname "$0")" && pwd)
repo_root=$(cd "$here/../../.." && pwd)
capture="$repo_root/checks/capture_tips.sh"

[ $# -eq 2 ] || { echo "usage: $0 <dir> <case>" >&2; exit 2; }
dir=$1
case_name=$2
work="$dir/repo"
path=logs/run-1-control.log

mkdir -p "$work"
git -C "$work" init -q -b main
git -C "$work" config user.name "live-log"
git -C "$work" config user.email "live-log@users.noreply.github.com"

commit() { # epoch, bytes-to-append (0 = empty commit), mode
  local epoch=$1 add=$2 mode=${3:-append}
  mkdir -p "$(dirname "$work/$path")"
  if [ "$mode" = rewrite ]; then
    printf 'rewritten\n' > "$work/$path"
  elif [ "$add" -gt 0 ]; then
    python3 - "$work/$path" "$add" <<'PY'
import sys
path, n = sys.argv[1], int(sys.argv[2])
with open(path, "ab") as stream:
    stream.write(b"x" * n)
PY
  fi
  git -C "$work" add -A
  GIT_AUTHOR_DATE="@$epoch +0000" GIT_COMMITTER_DATE="@$epoch +0000" \
    git -C "$work" commit -q --allow-empty -m "live console: control $epoch"
}

case "$case_name" in
  pass-control)
    for i in 0 1 2 3 4; do commit $((1000 + i * 20)) 1024; done ;;
  gap-too-long)
    commit 1000 1024; commit 1020 1024; commit 1140 1024; commit 1160 1024 ;;
  big-jump)
    commit 1000 1024; commit 1020 1024; commit 1740 2970000 ;;
  big-jump-on-time)
    commit 1000 1024; commit 1020 1024; commit 1040 100000 ;;
  quiet-gap)
    commit 1000 1024; commit 1020 1024; commit 1140 0; commit 1160 1024 ;;
  not-append-only)
    commit 1000 1024; commit 1020 1024; commit 1040 512 rewrite ;;
  chain-broken)
    commit 1000 1024; commit 1020 1024
    git -C "$work" checkout -q -b side HEAD~1
    commit 1030 2048
    git -C "$work" checkout -q main
    commit 1040 1024
    GIT_AUTHOR_DATE="@1050 +0000" GIT_COMMITTER_DATE="@1050 +0000" \
      git -C "$work" merge -q --no-ff -m "merge the side branch" side ;;
  clock-backwards)
    commit 1000 1024; commit 1040 1024; commit 1020 1024 ;;
  single-commit)
    commit 1000 1024 ;;
  empty-branch)
    git -C "$work" checkout -q --orphan empty
    git -C "$work" rm -q -rf --cached . >/dev/null 2>&1 || true
    rm -rf "$work/logs" ;;
  *)
    echo "unknown case $case_name" >&2; exit 2 ;;
esac

if [ "$case_name" = empty-branch ]; then
  bash "$capture" "$work" empty "$path" > "$dir/capture.tsv" 2>"$dir/capture.err"
  echo "$?" > "$dir/capture.rc"
else
  bash "$capture" "$work" main "$path" > "$dir/capture.tsv" 2>"$dir/capture.err"
  echo "$?" > "$dir/capture.rc"
fi
echo "$dir/capture.tsv"
