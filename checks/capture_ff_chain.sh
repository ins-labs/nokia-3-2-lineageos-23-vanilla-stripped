#!/usr/bin/env bash
# checks/capture_ff_chain.sh - is this branch's tip a fast-forward of the tip we last recorded?
#
# C3: "Fast-forward only; force-push/amend/rebase/squash/truncate = tampering = FAIL". The decision
# needs two facts and no opinions: the tip the ledger recorded, and the tip the branch has now. If
# the recorded tip is an ancestor of the new one, every commit that was there is still there - that
# is what a fast-forward means - and anything else means commits were removed, which is the thing
# the row calls tampering whatever the intent was.
#
# The capture does the one thing that needs git (ancestry) so the check never talks to a repository
# and the same capture decides the same way after the branch is gone.
#
#   usage: checks/capture_ff_chain.sh <repo-dir> <recorded-tip> [branch]
#   output:
#     # non-ff capture: branch=<name> recorded_tip=<sha> new_tip=<sha> ancestor=<yes|no>
#     # columns: sha parent ct subject
#     <sha> <parent> <committer epoch> <subject>
set -uo pipefail

repo=${1:?usage: capture_ff_chain.sh <repo-dir> <recorded-tip> [branch]}
recorded=${2:?usage: capture_ff_chain.sh <repo-dir> <recorded-tip> [branch]}
branch=${3:-HEAD}

new=$(git -C "$repo" rev-parse --verify "$branch" 2>/dev/null || true)
if [ -z "${new:-}" ]; then
  printf '# non-ff capture: branch=%s recorded_tip=%s new_tip=missing ancestor=unknown\n' \
    "$branch" "$recorded"
  exit 0
fi
# A recorded tip the repository does not hold is not evidence of a rewrite: it is a question this
# checkout cannot answer. A shallow clone fetches the pushed tip only, so `github.event.before` is
# absent by construction, and asking merge-base about an object that is not there answers "no" -
# which reads exactly like a force-push. Run 51050605678 refused our own fast-forward that way.
ancestor=absent
if [ -n "${recorded:-}" ] && git -C "$repo" cat-file -e "${recorded}^{commit}" 2>/dev/null; then
  ancestor=no
  if git -C "$repo" merge-base --is-ancestor "$recorded" "$new" 2>/dev/null; then
    ancestor=yes
  fi
fi
printf '# non-ff capture: branch=%s recorded_tip=%s new_tip=%s ancestor=%s\n' \
  "$branch" "$recorded" "$new" "$ancestor"
printf '# columns: sha parent ct subject\n'
git -C "$repo" rev-list --first-parent --format="%H %P %ct %s" "$new" "^${recorded}" 2>/dev/null \
  | awk '/^commit /{next} NF>=3{printf "%s %s %s", $1, $2, $3; $1="";$2="";$3=""; sub(/^ +/, ""); print " " $0}' \
  | sed -n '1,200p'
