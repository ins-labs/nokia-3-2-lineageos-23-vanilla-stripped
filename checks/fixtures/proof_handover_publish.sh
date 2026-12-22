#!/bin/sh
# The handover publication, proved on a local bare origin: the ref existing is not the handover.
#
#   sh checks/fixtures/proof_handover_publish.sh
#
# Run 51094857594 published a 0-byte halt-ready.json out of a ref that existed, because the block
# asked `git show` whether it worked and never asked what it got. The three states are proved here,
# and the fourth case is the one that must keep working: a real handover still publishes verbatim.
set -u
HERE=$(cd "$(dirname "$0")/.." && pwd)      # checks/
REPO=$(cd "$HERE/.." && pwd)
SCRIPT="$HERE/publish_handover.sh"
W=${W:-/tmp/gsi-handover-proof}
rm -rf "$W"; mkdir -p "$W"
FAILED=0

origin="$W/origin.git"
git init -q --bare "$origin"
seed="$W/seed"; git init -q "$seed"
git -C "$seed" config user.email proof@ins-labs.invalid; git -C "$seed" config user.name proof

push_payload() {   # <ref-name> <file-with-payload>
    cp "$2" "$seed/halt-ready.json"
    git -C "$seed" add halt-ready.json
    git -C "$seed" commit -qm "payload for $1"
    git -C "$seed" push -q "$origin" "HEAD:refs/heads/$1"
}

ok()   { echo "  CASE OK: $1"; }
bad()  { echo "  CASE FAIL: $1"; FAILED=1; }

echo "=== 1. no ref at all: absent, named, and nothing published"
dst="$W/dst-1"
out=$(sh "$SCRIPT" "$origin" run-absent "$dst" 2>&1)
echo "    $out"
if [ ! -f "$dst/halt-ready.json" ] && grep -q 'HANDOVER-MARKER state=absent' "$dst/halt-ready.absent.txt" 2>/dev/null; then
    ok "a missing ref is recorded as absent, not published"
else
    bad "a missing ref was not recorded as absent ($out)"
fi

echo "=== 2. the ref exists with an empty payload: broken, named, and nothing published"
: > "$W/empty.json"
push_payload "ins/halt-ready/run-empty" "$W/empty.json"
dst="$W/dst-2"
out=$(sh "$SCRIPT" "$origin" run-empty "$dst" 2>&1)
echo "    $out"
if [ ! -f "$dst/halt-ready.json" ] && grep -q 'HANDOVER-MARKER state=broken' "$dst/halt-ready.absent.txt" 2>/dev/null \
   && grep -q 'empty (0 bytes)' "$dst/halt-ready.absent.txt"; then
    ok "an empty payload is broken, not a handover"
else
    bad "an empty payload was published or recorded without a state ($out)"
fi

echo "=== 3. the ref exists with a payload that is not a JSON object: broken, named"
printf '{"run": "x", "branches": [' > "$W/garbage.json"
push_payload "ins/halt-ready/run-garbage" "$W/garbage.json"
dst="$W/dst-3"
out=$(sh "$SCRIPT" "$origin" run-garbage "$dst" 2>&1)
echo "    $out"
if [ ! -f "$dst/halt-ready.json" ] && grep -q 'HANDOVER-MARKER state=broken' "$dst/halt-ready.absent.txt" 2>/dev/null; then
    ok "an unparseable payload is broken, not a handover"
else
    bad "an unparseable payload was published or recorded without a state ($out)"
fi

echo "=== 4. the ref exists with a real handover: published verbatim, no marker"
printf '{\n "run": "run-good",\n "branches": ["logs/run-good/actions"],\n "missing": []\n}\n' > "$W/good.json"
push_payload "ins/halt-ready/run-good" "$W/good.json"
dst="$W/dst-4"
out=$(sh "$SCRIPT" "$origin" run-good "$dst" 2>&1)
echo "    $out"
if [ -f "$dst/halt-ready.json" ] && [ ! -f "$dst/halt-ready.absent.txt" ] \
   && cmp -s "$W/good.json" "$dst/halt-ready.json"; then
    ok "a valid handover is published byte for byte and no marker is written"
else
    bad "a valid handover was not published verbatim ($out)"
fi

echo "=== 5. the ref exists but carries no halt-ready.json: broken, not absent"
printf 'not the handover\n' > "$W/other.json"
cp "$W/other.json" "$seed/other.txt"
git -C "$seed" rm -q halt-ready.json
git -C "$seed" add other.txt
git -C "$seed" commit -qm "a ref with no handover payload"
git -C "$seed" push -q "$origin" "HEAD:refs/heads/ins/halt-ready/run-nopayload"
dst="$W/dst-5"
out=$(sh "$SCRIPT" "$origin" run-nopayload "$dst" 2>&1)
echo "    $out"
if [ ! -f "$dst/halt-ready.json" ] && grep -q 'HANDOVER-MARKER state=broken' "$dst/halt-ready.absent.txt" 2>/dev/null; then
    ok "a ref without the payload file is broken, and says so instead of publishing nothing quietly"
else
    bad "a ref without the payload file was not recorded as broken ($out)"
fi

echo "=== 6. the workflow calls this script, and the old inline block is gone"
if grep -q 'publish_handover.sh' "$REPO/.github/workflows/lane-boot-control.yml" \
   && ! grep -q 'halt-ready.json" > "$dst/halt-ready.json"' "$REPO/.github/workflows/lane-boot-control.yml"; then
    ok "lane-boot-control.yml publishes through the script and no longer copies the payload inline"
else
    bad "lane-boot-control.yml still carries the inline copy, or does not call the script"
fi

echo "---"
if [ "$FAILED" -eq 0 ]; then
    echo "PROOF OK: absent, broken (empty, unparseable, missing payload) and published are each named, and only a real handover is published"
else
    echo "PROOF FAILED"
fi
exit "$FAILED"
