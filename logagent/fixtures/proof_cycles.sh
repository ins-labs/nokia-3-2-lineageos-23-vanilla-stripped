#!/bin/sh
# §15.3 countdown machinery, proved per case: plant the fault, show the exact finding,
# then the clean path.  Each case is a real lane on a fresh local origin — real producers,
# a real lane process, a real verifier, a real log agent, real git branches — and each ends
# with CHK-LOGTEST (from the rule-enforcement tree) run on that lane's own artefacts.
#
#   CHK=/path/to/checks/check_logtest.py sh fixtures/proof_cycles.sh clean
#   cases: none noreply canary forge epoch overrun clean interval-floor
#
# No network, no credential, no GitHub write, no QEMU, no Docker.
set -u
HERE=$(cd "$(dirname "$0")/.." && pwd)
WORK=${WORK:-/tmp/gsi-cycles}
OUT=${OUT:-$HERE/out-cycles}
CASE=${1:-clean}
CHK=${CHK:-}

case "$CASE" in
  none)           SCENARIO=run-cycle-none; CYCLES=0; PF=""; VF=""; LF="" ;;
  noreply)        SCENARIO=run-cycle; CYCLES=1; PF="--reply-timeout 8"; VF=""; LF="--no-replies" ;;
  canary)         SCENARIO=run-cycle; CYCLES=1; PF=""; VF="--drop-canary qemu"; LF="" ;;
  forge)          SCENARIO=run-cycle; CYCLES=1; PF=""; VF=""; LF="--forge-lines" ;;
  epoch)          SCENARIO=run-cycle; CYCLES=1; PF=""; VF=""; LF="--stale-epoch" ;;
  overrun)        SCENARIO=run-cycle; CYCLES=2; PF=""; VF="--body-delay 65 --enforce-max 60"; LF="" ;;
  clean)          SCENARIO=run-cycle; CYCLES=2; PF=""; VF=""; LF="" ;;
  interval-floor) SCENARIO=derive; CYCLES=0; PF=""; VF=""; LF="" ;;
  *) echo "unknown case $CASE" >&2; exit 2 ;;
esac

W="$WORK/$CASE"; O="$OUT/$CASE"
mkdir -p "$OUT"
if [ "$CASE" = interval-floor ]; then
  # a planted copy of the clean run: cycle 2's zero moved 40 s closer, which is
  # exactly the B5 floor the check owns
  rm -rf "$W"; cp -a "$WORK/clean" "$W"
  python3 - "$W" <<'PY'
import json, pathlib, sys
w = pathlib.Path(sys.argv[1])
p = w / "logs" / "clean" / "challenge-2.json"
c = json.loads(p.read_text())
c["zero_mono"] = round(c["zero_mono"] - 40.0, 3)
p.write_text(json.dumps(c, indent=2, sort_keys=True))
print("planted: challenge-2 zero_mono moved 40 s earlier")
PY
else
  rm -rf "$W" "$O"
  # shellcheck disable=SC2086
  python3 "$HERE/bin/preflight.py" --work "$W" --run "$CASE" --out "$O" --fresh \
      --cycle-min 60 --cycle-max 60 $PF || exit 3
  set --
  for f in $VF; do set -- "$@" "--verifier-flag=$f"; done
  for f in $LF; do set -- "$@" "--logagent-flag=$f"; done
  timeout 400 python3 "$HERE/bin/harness.py" "$SCENARIO" --work "$W" --out "$O" \
      --cycles "$CYCLES" "$@" > "$O/harness.out" 2>&1
  echo "harness exit=$? (case $CASE)"
fi

RUN=$(ls "$W/logs" 2>/dev/null | head -1)
[ "$CASE" = interval-floor ] && RUN=clean
echo "=== case: $CASE  run-dir: $W/logs/$RUN"
echo "--- the machinery's own verdict(s)"
for f in "$O"/cycle-*.json; do
  [ -f "$f" ] || continue
  python3 - "$f" <<'PY'
import json, sys
v = json.load(open(sys.argv[1]))
print(f"cycle {v.get('cycle')}: {v.get('verdict')} zero_mono={v.get('zero_mono')} "
      f"epoch={v.get('epoch')} reply_epoch={v.get('reply_epoch')}")
for c in v.get("checks") or []:
    print("    " + str(c)[:200])
for src, e in sorted((v.get("per_source") or {}).items()):
    print(f"    {src}: seq={e.get('reported_seq')} off={e.get('off')} ok={e.get('ok')} "
          f"latency={e.get('latency_s')}")
PY
done
if [ -f "$O/cycle-watch.jsonl" ]; then
  echo "--- the countdown as the harness saw it"
  cat "$O/cycle-watch.jsonl"
fi
echo "--- the check on this lane's artefacts"
if [ -n "$CHK" ] && [ -f "$CHK" ]; then
  # The check's exit status is what this case is asserting, so it must come from python3 and
  # not from tail: in a pipeline $? is the last command's status, which is always 0, and a
  # transcript that prints "check exit=0" for a failing check is worse than no transcript.
  python3 "$CHK" --run-dir "$W/logs/$RUN" > "$O/check.out" 2>&1
  check_rc=$?
  tail -25 "$O/check.out"
  echo "check exit=$check_rc"
else
  echo "CHK not set: skipping the checker (set CHK=/path/checks/check_logtest.py)"
fi
