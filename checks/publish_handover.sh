#!/bin/sh
# Publish the log agent's handover out of the ref that carries it, or record why there is none.
#
#   usage: publish_handover.sh <log-origin> <log-run> <dst-dir>
#
# The ref existing is not the same as the handover existing. Run 51094857594 published a 0-byte
# halt-ready.json: the ref was there, `git show` exited 0, and the block copied an empty file out
# and called it a handover. Existence was treated as sufficiency and the payload was never read.
#
# Three states, each named:
#   published - the payload is a non-empty JSON object; it is copied verbatim
#   absent    - there is no such ref: nothing was handed over
#   broken    - the ref exists, but the payload is empty, unreadable, or not a JSON object
#
# Only `published` writes halt-ready.json. `absent` and `broken` write halt-ready.absent.txt with
# the state and the reason, so a reader who looks for the marker finds out which one it was. The
# script never fails the evidence step: an evidence step that dies because it did not like what it
# found hides the run it is recording.
set -u
origin=${1:?usage: publish_handover.sh <log-origin> <log-run> <dst-dir>}
run=${2:?usage: publish_handover.sh <log-origin> <log-run> <dst-dir>}
dst=${3:?usage: publish_handover.sh <log-origin> <log-run> <dst-dir>}
mkdir -p "$dst" 2>/dev/null || exit 0

ref="refs/heads/ins/halt-ready/$run"
json="$dst/halt-ready.json"
marker="$dst/halt-ready.absent.txt"
tmp="$dst/.halt-ready.json.tmp"
rm -f "$json" "$marker" "$tmp"

mark() {    # state reason
    rm -f "$tmp"
    printf 'HANDOVER-MARKER state=%s reason="%s"\n' "$1" "$2" > "$marker"
    echo "handover: $1 - $2 (recorded in $marker)"
    exit 0
}

if ! git -C "$origin" rev-parse -q --verify "$ref" >/dev/null 2>&1; then
    mark absent "no $ref in $origin"
fi
if ! git -C "$origin" show "$ref:halt-ready.json" > "$tmp" 2>/dev/null; then
    mark broken "the ref exists but halt-ready.json could not be read from it"
fi
bytes=$(wc -c < "$tmp" 2>/dev/null | tr -d ' ')
bytes=${bytes:-0}
if [ "$bytes" -eq 0 ]; then
    mark broken "the ref exists but halt-ready.json is empty (0 bytes)"
fi
if ! python3 -c 'import json,sys
try:
    d = json.load(open(sys.argv[1]))
except Exception:
    sys.exit(1)
sys.exit(0 if isinstance(d, dict) and d else 1)' "$tmp" 2>/dev/null; then
    mark broken "the ref exists but halt-ready.json is not a non-empty JSON object ($bytes bytes)"
fi
mv "$tmp" "$json" || mark broken "the payload could not be moved into place"
echo "handover: published $json ($bytes bytes)"
exit 0
