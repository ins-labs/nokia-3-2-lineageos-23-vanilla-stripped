#!/bin/sh
# One command, local only: a bare origin per scenario, four scenarios, the
# measured report.  No network, no credentials, no GitHub write, no browser.
#
#   sh run-proof.sh                        # everything, in order
#   SCENARIOS=run-a sh run-proof.sh        # one stage (used while building)
#   FRESH=0 SCENARIOS=run-b sh run-proof.sh  # keep the work dir and the out dir
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=${WORK:-/tmp/gsi-logagent-proof}
OUT=${OUT:-$HERE/out}
FRESH=${FRESH:-1}
SCENARIOS=${SCENARIOS:-"run-a run-b run-c run-d"}
if [ "$FRESH" = 1 ]; then
  # a previous invocation must not leave a producer or agent behind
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
if [ "$SCENARIOS" = "run-a run-b run-c run-d" ]; then
  python3 "$HERE/bin/report.py" --out "$OUT" --repo "$HERE/.."
fi
