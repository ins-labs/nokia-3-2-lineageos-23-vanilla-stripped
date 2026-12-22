#!/usr/bin/env bash
# tests/run-all.sh - run every tests/<dir>/test_*.py, and fail on any of them, or on finding none.
#
#   usage: tests/run-all.sh [tests-dir] [minimum-count]
#
# The 22 test directories under tests/ were running for nobody: no workflow invoked any of them,
# so a red test could sit in a pushed branch indefinitely, which is exactly what happened to
# tests/win-evidence-exit between aac2514 and b95525e. A runner that finds no tests and exits 0
# would repeat that failure in a new shape, so a count below the minimum is a failure here, not a
# quiet pass.
#
# Two things this runner owes a reader in CI, where the step log is not always reachable:
#   * the name of every red test, its exit code and the tail of its output, on stdout and in
#     $GITHUB_STEP_SUMMARY when that is set;
#   * a counted, named skip. A test that cannot run on this machine exits 77 and says why on its
#     first line; the runner prints "SKIPPED: <path>: <reason>" and counts it. A skip is never
#     silent and never a green: the summary states how many ran, how many passed, how many
#     skipped and how many failed.
set -uo pipefail

here=$(cd "$(dirname "$0")" && pwd)
root=${1:-$here}
min=${2:-20}

mapfile -t files < <(ls "$root"/*/test_*.py 2>/dev/null | sort)
echo "test files found: ${#files[@]} under $root (minimum $min)"
if [ "${#files[@]}" -lt "$min" ]; then
  echo "::error::only ${#files[@]} test files found under $root, minimum $min: a runner that finds nothing must not pass" >&2
  exit 1
fi

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

passed=0
skipped=0
failed=0
failed_names=()
skipped_names=()

for t in "${files[@]}"; do
  out="$work/$(echo "$t" | tr '/.' '__').log"
  echo "===== $t"
  python3 "$t" > "$out" 2>&1
  rc=$?
  case "$rc" in
    0)
      passed=$((passed + 1))
      tail -1 "$out" | sed 's/^/    /'
      ;;
    77)
      skipped=$((skipped + 1))
      reason=$(grep -m1 '^SKIP' "$out" | sed 's/^SKIP[ :]*//')
      [ -n "$reason" ] || reason="exit 77 with no SKIP line"
      skipped_names+=("$t: $reason")
      echo "    SKIPPED: $reason"
      ;;
    *)
      failed=$((failed + 1))
      failed_names+=("$t (exit $rc)")
      echo "    FAILED (exit $rc), last 40 lines:"
      tail -40 "$out" | sed 's/^/      /'
      ;;
  esac
done

summary() {
  echo
  echo "ran=${#files[@]} passed=$passed skipped=$skipped failed=$failed"
  for n in "${skipped_names[@]:-}"; do [ -n "$n" ] && echo "SKIPPED: $n"; done
  for n in "${failed_names[@]:-}"; do [ -n "$n" ] && echo "FAILED: $n"; done
}
summary

if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then
  {
    echo "## tests/run-all.sh"
    echo ""
    echo "| | count |"
    echo "|---|---|"
    echo "| files | ${#files[@]} |"
    echo "| passed | $passed |"
    echo "| skipped | $skipped |"
    echo "| failed | $failed |"
    for n in "${failed_names[@]:-}"; do [ -n "$n" ] && echo "" && echo "- FAILED: \`$n\`"; done
    for n in "${skipped_names[@]:-}"; do [ -n "$n" ] && echo "" && echo "- SKIPPED: \`$n\`"; done
  } >> "$GITHUB_STEP_SUMMARY"
fi

if [ "$failed" -eq 0 ]; then
  echo "ALL TESTS PASSED (${#files[@]} files, $skipped skipped)"
  exit 0
fi
echo "TESTS FAILED ($failed of ${#files[@]} files)" >&2
exit 1
