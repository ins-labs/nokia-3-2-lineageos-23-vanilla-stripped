#!/usr/bin/env bash
# checks/capture_verdict_branch.sh - a verdict branch's commits and who wrote each one.
#
# C15 is "Verdict branch sole writer log agent; owner write = FAIL". The record that decides it is
# the branch itself: every commit carries an author and a committer, and the rule is about which
# identity those are. This capture reads the branch with git plumbing and writes one line per
# commit, oldest first, so a check can decide it without talking to git.
#
# usage:
#   checks/capture_verdict_branch.sh <repo-dir> <branch> > capture.tsv
#
# Output (tab separated; `#` header lines are comments):
#   # verdict-branch capture: branch=<branch>
#   # columns: sha parent author_name author_email committer_name committer_email ct subject
#   # tip: <sha of the branch tip this capture ended at>
#   <sha> <parent or -> <author name> <author email> <committer name> <committer email> <ct> <subject>
set -uo pipefail
repo=${1:?repo dir}
branch=${2:?branch}
git -C "$repo" rev-parse --verify --quiet "refs/heads/$branch" >/dev/null || {
  echo "capture-verdict-branch: no branch $branch in $repo" >&2; exit 1; }
printf '# verdict-branch capture: branch=%s\n' "$branch"
printf '# columns: sha parent author_name author_email committer_name committer_email ct subject\n'
printf '# tip: %s\n' "$(git -C "$repo" rev-parse "refs/heads/$branch")"
git -C "$repo" log --reverse --format='%H%x09%P%x09%an%x09%ae%x09%cn%x09%ce%x09%ct%x09%s' "refs/heads/$branch" |
  awk -F'\t' 'BEGIN{OFS="\t"} { if ($2 == "") $2 = "-"; print }'
