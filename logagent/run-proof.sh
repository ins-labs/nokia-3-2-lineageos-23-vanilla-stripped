#!/bin/sh
# One command, local only: a bare origin per scenario, three scenarios, the
# measured report.  No network, no credentials, no GitHub write, no browser.
#
#   sh run-proof.sh                          # everything, in order
#   SCENARIOS=run-e sh run-proof.sh          # one stage
#   FRESH=0 SCENARIOS=run-f sh run-proof.sh  # keep the work dir and the out dir
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=${WORK:-/tmp/gsi-logagent-proof}
OUT=${OUT:-$HERE/out}
FRESH=${FRESH:-1}
SCENARIOS=${SCENARIOS:-"run-e run-f run-g run-h"}
if [ "$FRESH" = 1 ]; then
  pkill -f 'producer[.]py' 2>/dev/null || true
  pkill -f 'logagent[.]py' 2>/dev/null || true
  pkill -f 'ackmeas[.]py' 2>/dev/null || true
  pkill -f 'lane[.]py' 2>/dev/null || true
  sleep 1
  rm -rf "$ROOT" "$OUT"
  mkdir -p "$OUT"
fi
for RUN in $SCENARIOS; do
  W="$ROOT/$RUN"
  python3 "$HERE/bin/preflight.py" --work "$W" --run "$RUN" --out "$OUT/$RUN" --fresh
  python3 "$HERE/bin/harness.py" "$RUN" --work "$W" --out "$OUT/$RUN"
done
# the §15.3 countdown machinery has its own per-case proof: fixtures/proof_cycles.sh
if [ "$SCENARIOS" = "run-e run-f run-g run-h" ]; then
  python3 "$HERE/bin/report.py" --out "$OUT" --repo "$HERE/.."
fi
