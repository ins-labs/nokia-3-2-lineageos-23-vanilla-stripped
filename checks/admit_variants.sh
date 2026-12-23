#!/usr/bin/env bash
# checks/admit_variants.sh - the harness's admission, one variant at a time.
#
# `.github/workflows/harness.yml` boots a matrix of variants. A single shared manifest over that
# matrix would under-declare what each variant relies on, which is the failure the lane bar exists
# to catch, so every variant has its own manifest and this script admits each one on its own file:
#
#   checks/lanes/harness-<variant>.yml
#
# A variant with no manifest is refused, not admitted by default: an unlisted variant is the case
# a shared manifest would have quietly covered.
#
# The override is the lane bar's own, unchanged: ALLOW_PRE_RULES=on passes --allow-pre-rules and
# needs ALLOW_PRE_RULES_REASON. It waives only LANE-ROW-UNENFORCED. It never waives a missing or
# malformed manifest, an unknown row, a declared gap or a failing gate; coverage.py decides that,
# this script only carries the switch and the reason.
#
#   usage: checks/admit_variants.sh [--lanes-dir DIR] VARIANT [VARIANT...]
#   exit:  0 when every named variant is admitted; otherwise the first refusal's coverage.py code
#          2 when the script itself cannot run (no variant named, a variant name that is not one)
set -uo pipefail

here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/.." && pwd)
lanes="$root/checks/lanes"
variants=()

while [ $# -gt 0 ]; do
  case "$1" in
    --lanes-dir)
      [ $# -ge 2 ] || { echo "FATAL ADMISSION --lanes-dir needs a directory" >&2; exit 2; }
      lanes=$2
      shift 2
      ;;
    --lanes-dir=*)
      lanes=${1#*=}
      shift
      ;;
    -h|--help)
      sed -n '2,22p' "$0" | sed 's/^# \{0,1\}//'
      exit 0
      ;;
    --*)
      echo "FATAL ADMISSION unknown option $1" >&2
      exit 2
      ;;
    *)
      variants+=("$1")
      shift
      ;;
  esac
done

if [ "${#variants[@]}" -eq 0 ]; then
  echo "FATAL ADMISSION no variant named: admission with no variant would admit nothing and pass" >&2
  exit 2
fi

if [ ! -d "$lanes" ]; then
  echo "FATAL ADMISSION $lanes is not a directory, so no variant's manifest can be read" >&2
  exit 2
fi

rc=0
for variant in "${variants[@]}"; do
  # The name becomes a path, so it has to be a name. The matrix comes from the plan job, but a
  # variant that could walk out of checks/lanes/ is refused here rather than read there.
  case "$variant" in
    ''|*/*|*..*|.*)
      echo "FATAL ADMISSION BAD-VARIANT '$variant' is not a variant name: a variant names its own manifest, so it cannot be a path" >&2
      [ "$rc" -eq 0 ] && rc=2
      continue
      ;;
  esac
  manifest="$lanes/harness-$variant.yml"
  args=(--lane "$manifest")
  if [ "${ALLOW_PRE_RULES:-off}" = "on" ]; then
    if [ -z "${ALLOW_PRE_RULES_REASON:-}" ]; then
      echo "FATAL ADMISSION NO-REASON ALLOW_PRE_RULES=on for variant $variant and no reason: an override nobody signed is the switch this bar replaces" >&2
      [ "$rc" -eq 0 ] && rc=37
      continue
    fi
    # The run's own log carries the two values as they were read at this moment, by name, so the
    # override is attributable from the log alone.
    echo "ADMISSION override-read variant=$variant ALLOW_PRE_RULES=${ALLOW_PRE_RULES:-unset} ALLOW_PRE_RULES_REASON=${ALLOW_PRE_RULES_REASON}"
    args+=(--allow-pre-rules)
    args+=(--allow-pre-rules-reason "$ALLOW_PRE_RULES_REASON")
  fi
  echo "== variant $variant: $manifest"
  if python3 "$root/checks/coverage.py" "${args[@]}"; then
    echo "PASS ADMISSION variant=$variant manifest=$manifest"
  else
    code=$?
    echo "FAIL ADMISSION variant=$variant manifest=$manifest refused=$code; the boot job for this variant does not run" >&2
    [ "$rc" -eq 0 ] && rc=$code
  fi
done

exit "$rc"
