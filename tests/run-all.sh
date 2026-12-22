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

fail=0
for t in "${files[@]}"; do
  echo "===== $t"
  if ! python3 "$t"; then
    echo "FAILED: $t" >&2
    fail=1
  fi
done

if [ "$fail" -eq 0 ]; then
  echo "ALL TESTS PASSED (${#files[@]} files)"
else
  echo "TESTS FAILED (${#files[@]} files, at least one red)" >&2
fi
exit "$fail"
