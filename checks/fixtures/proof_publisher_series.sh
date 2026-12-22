#!/bin/sh
# checks/fixtures/proof_publisher_series.sh - the series capture keeps stderr out, and the parser
# stays strict.
#
#   sh checks/fixtures/proof_publisher_series.sh
#
# Step 13 merged stderr into publisher-series.txt, so a git push failure (`! UNKNOWN [remote ...]`)
# became a series row and check_publisher_timer.py answered CAPTURE-MALFORMED on every lane - 110
# such rows on 51094857594, 176 on 51089708683 - which is why C19's red had no visible reason. Two
# things have to be true at once, and this proof requires both:
#   * a valid series with git lines on stderr still decides on the series (exit 0, no git text in it);
#   * a genuinely malformed series row still fails (exit 2, CAPTURE-MALFORMED named).
# The second case is what stops the first from being "the check was relaxed".
set -u
HERE=$(cd "$(dirname "$0")/.." && pwd)          # checks/
REPO=$(cd "$HERE/.." && pwd)
RUNNER="$HERE/run_publisher_series.sh"
CHECK="$HERE/check_publisher_timer.py"
W=${W:-/tmp/gsi-publisher-series-proof}
rm -rf "$W"; mkdir -p "$W/out"
FAILED=0
ok()  { echo "  CASE OK: $1"; }
bad() { echo "  CASE FAIL: $1"; FAILED=1; }

# A producer that behaves like the real one on a lane where the publisher pushed and git refused:
# valid series rows on stdout, git's own words on stderr.
cat > "$W/producer.sh" <<'PROD'
#!/bin/sh
echo "# publisher-series capture: out=$1 run=proof"
echo "# columns: utc kind detail"
echo "2026-12-22T16:00:00Z PUBLISH console=3 logcat=2 host=1"
echo "2026-12-22T16:00:20Z PUBLISH console=4 logcat=3 host=1"
echo "2026-12-22T16:00:40Z MILESTONE flashed_image"
echo "! UNKNOWN [remote rejected] 5c5233e -> rule-enforcement (fetch first)" >&2
echo "To github.com:ins-labs/x.git" >&2
echo " ! [remote rejected] HEAD -> refs/heads/feed (non-fast-forward)" >&2
PROD
chmod +x "$W/producer.sh"

echo "=== 1. a git push line on stderr does not become a series row"
PRODUCER="$W/producer.sh" sh "$RUNNER" "$W/out" "$W/series.txt" "$W/stderr.txt"
echo "--- series:"; sed 's/^/    /' "$W/series.txt"
echo "--- stderr:"; sed 's/^/    /' "$W/stderr.txt"
out=$(python3 "$CHECK" "$W/series.txt" 2>&1); rc=$?
echo "--- check exit=$rc"; echo "$out" | tail -3 | sed 's/^/    /'
if [ "$rc" -eq 0 ] && ! grep -q "remote\|github.com" "$W/series.txt" \
   && grep -q "remote rejected" "$W/stderr.txt"; then
    ok "the series carries only series rows, git's lines are in the stderr file, and the check decides on the series (exit 0)"
else
    bad "the capture let stderr into the series, or the check could not decide (exit=$rc)"
fi

echo "=== 2. a genuinely malformed series row still fails, and the parser was not relaxed"
{
    echo "# publisher-series capture: out=$W/out run=proof"
    echo "# columns: utc kind detail"
    echo "2026-12-22T16:00:00Z PUBLISH console=3 logcat=2 host=1"
    echo "! UNKNOWN [remote rejected] 5c5233e -> rule-enforcement"
    echo "2026-12-22T16:00:40Z PUBLISH console=4 logcat=3 host=1"
} > "$W/malformed.txt"
out=$(python3 "$CHECK" "$W/malformed.txt" 2>&1); rc=$?
echo "--- check exit=$rc"; echo "$out" | head -2 | sed 's/^/    /'
if [ "$rc" -eq 2 ] && echo "$out" | grep -q "CAPTURE-MALFORMED"; then
    ok "a malformed row is still CAPTURE-MALFORMED exit 2"
else
    bad "a malformed row no longer fails (exit=$rc)"
fi

echo "=== 3. the workflow goes through the wrapper and merges nothing"
line=$(grep -n "run_publisher_series.sh" "$REPO/.github/workflows/lane-boot-control.yml" | head -1)
echo "    $line"
merged=$(grep -n 'capture_publish_series.sh "\$out".*2>&1' "$REPO/.github/workflows/lane-boot-control.yml" || true)
if [ -n "$line" ] && [ -z "$merged" ]; then
    ok "step 13 calls the wrapper and no longer merges stderr into the series capture"
else
    bad "step 13 still merges stderr into the series capture: ${merged:-no wrapper call}"
fi

echo "---"
if [ "$FAILED" -eq 0 ]; then
    echo "PROOF OK: stderr is kept out of the series, the series decides, and a malformed row still fails"
else
    echo "PROOF FAILED"
fi
exit "$FAILED"
