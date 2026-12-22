#!/usr/bin/env bash
# checks/capture_tips.sh - capture a feed branch's own commit log, for CHK-TIP-ADVANCE.
#
# C2 is "Push every 60 s or 64 KiB, flush+fsync before commit, exact snapshot". The history that
# rule is about is the run's own feed branch (`run-logs/<run_id>`), which scripts/live-log.sh
# commits and pushes on a fixed interval. Nothing handed that history to a check, so this script
# does: it reads the branch with git plumbing and writes one line per commit, in the branch's own
# order, with the facts the check needs and nothing it would have to trust.
#
# usage:
#   checks/capture_tips.sh <repo-dir> <branch> <path-in-branch> > capture.tsv
#
# Output (tab separated; `#` header lines are comments):
#
#   # tip-advance capture: branch=run-logs/50992072790 path=logs/50992072790-control.log
#   # columns: sha parent ct size blob_sha256 prefix_sha256
#   # tip: <sha of the branch tip this capture ended at>
#   <sha> <parent sha or -> <committer epoch> <blob bytes> <sha256 of the blob> <sha256 of its first min(size, prev size) bytes>
#
# What each column is for:
#
#   parent        every row's parent must be the row before it. A merge, a rebase or a second root
#                 shows up here as a chain that is not one line.
#   ct            the committer epoch. Two consecutive rows give the gap between pushes.
#   size          the blob's size at that commit. The difference between two rows is how many bytes
#                 that push published.
#   blob_sha256   the blob itself, so the check can tell two commits with one size apart.
#   prefix_sha256 the blob truncated to the previous row's size. Equal to the previous row's
#                 blob_sha256 means the file only grew: nothing was rewritten or truncated. This is
#                 the append-only property, captured without carrying the whole log around.
#
# The script refuses rather than guesses: a branch that does not exist, a path that is not in the
# branch, or an empty branch exits 2 with a named line, so a capture that failed is never read as a
# lane that pushed nothing.
set -uo pipefail

usage() {
  echo "usage: $0 <repo-dir> <branch> <path-in-branch>" >&2
  exit 2
}

[ $# -eq 3 ] || usage
repo=$1
branch=$2
path=$3

die() { echo "FATAL CHK-TIP-ADVANCE CAPTURE-$1 $2" >&2; exit 2; }

[ -d "$repo/.git" ] || die REPO "$repo is not a git repository"
git -C "$repo" rev-parse --verify --quiet "$branch^{commit}" >/dev/null \
  || die BRANCH "$branch is not a commit in $repo"

tip=$(git -C "$repo" rev-parse "$branch")
rows=$(git -C "$repo" log --reverse --format='%H|%P|%ct' "$branch") || die BRANCH "git log failed for $branch"
[ -n "$rows" ] || die EMPTY "$branch has no commits"

echo "# tip-advance capture: branch=$branch path=$path"
echo "# columns: sha parent ct size blob_sha256 prefix_sha256"
echo "# tip: $tip"

prev_size=""
while IFS='|' read -r sha parents ct; do
  [ -n "$sha" ] || continue
  # A merge commit has more than one parent. It is recorded as-is so the check can refuse it,
  # rather than being flattened here into a chain that looks linear.
  parent=${parents%% *}
  [ -n "$parent" ] || parent=-
  blob=$(git -C "$repo" rev-parse "$sha:$path" 2>/dev/null) \
    || die PATH "$path is not in commit $sha"
  size=$(git -C "$repo" cat-file -s "$blob") || die PATH "cannot size $blob at $sha"
  blob_sha=$(git -C "$repo" cat-file blob "$blob" | sha256sum | cut -d' ' -f1)
  if [ -z "$prev_size" ]; then
    prefix_sha=-
  elif [ "$prev_size" -le "$size" ]; then
    prefix_sha=$(git -C "$repo" cat-file blob "$blob" | head -c "$prev_size" | sha256sum | cut -d' ' -f1)
  else
    # The file shrank; the whole blob is shorter than the previous row, so the "prefix" is the
    # blob itself and the check's size comparison is what names the shrink.
    prefix_sha=$blob_sha
  fi
  printf '%s\t%s\t%s\t%s\t%s\t%s\n' "$sha" "$parent" "$ct" "$size" "$blob_sha" "$prefix_sha"
  prev_size=$size
done <<<"$rows"

# The last row has to be the tip the header names, or the capture is a partial read of the branch
# and says nothing about what came after it.
last=$(git -C "$repo" rev-parse "$(git -C "$repo" log --reverse --format='%H' "$branch" | tail -1)")
[ "$last" = "$tip" ] || die STALE "the last captured commit $last is not the branch tip $tip"
exit 0
