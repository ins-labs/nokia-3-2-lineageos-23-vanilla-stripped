#!/bin/sh
# §15.1 source 5: QEMU's own -D trace, and the forwarder that tails it.
#
# Two claims, proved separately:
#   1. the lane's real QEMU command line carries -D "$out/captures/qemu.raw.log"
#      -d guest_errors,cpu_reset, i.e. the path the qemu forwarder tails;
#   2. a writer that honours -D the way QEMU does puts its trace exactly where the
#      forwarder picks it up, so logs/<run>/qemu.log is QEMU's lines with the B3
#      prefix rather than a synthetic stand-in.
#
# There is no QEMU in this box, so (2) uses a QEMU-shaped stub: it parses -D from its
# own argv and writes its trace there, and it is the only writer of that file. That is
# what is being proved - the path agreement, not QEMU's own output.
#
#   sh fixtures/proof_qemu_trace.sh [CHK=/path/checks/check_logtest.py]
set -u
HERE=$(cd "$(dirname "$0")/.." && pwd)          # logagent/
REPO=$(cd "$HERE/.." && pwd)
CHK=${CHK:-}
W=${WORK:-/tmp/gsi-qemu-proof}
CAP="$W/captures"
RUN="qemu-trace"

pkill -f "gsi[-]qemu-proof" 2>/dev/null || true
sleep 0.5
rm -rf "$W"; mkdir -p "$CAP" "$W/bin"

echo "=== 1. the lane's own QEMU argv"
if grep -qF -- '-D "$out/captures/qemu.raw.log" -d guest_errors,cpu_reset' "$REPO/scripts/vm.sh"; then
  grep -nF -- '-D "$out/captures/qemu.raw.log"' "$REPO/scripts/vm.sh" | sed 's/^/  /'
  echo "ARGV OK: QEMU's trace goes to \$out/captures/qemu.raw.log"
else
  echo "ARGV MISSING: scripts/vm.sh does not point -D at the captures dir"
  exit 1
fi
echo "  the forwarder tails: $(python3 - <<'PY'
import sys
sys.path.insert(0, '/tmp/v/logagent/bin')
from lanestart import DEFAULT_CAPTURE
print(DEFAULT_CAPTURE['qemu'])
PY
)"

echo "=== 2. a writer that honours -D, and the forwarder that tails it"
cat > "$W/bin/qemu-system-aarch64" <<'STUB'
#!/bin/sh
# QEMU-shaped: the trace goes to whatever -D names, and nothing else writes that file.
D=""
while [ $# -gt 0 ]; do
  case "$1" in
    -D) D=$2; shift 2 ;;
    -d) shift 2 ;;
    *) shift ;;
  esac
done
[ -n "$D" ] || { echo "stub: no -D" >&2; exit 1; }
i=0
while [ "$i" -lt 8 ]; do
  echo "qemu: guest_errors pc=0x$(printf '%x' $((i * 4 + 4096))) vcpu=0" >> "$D"
  echo "qemu: cpu_reset vcpu=0 reason=power-on" >> "$D"
  i=$((i + 1))
  sleep 1
done
STUB
chmod +x "$W/bin/qemu-system-aarch64"

PATH="$W/bin:$PATH" qemu-system-aarch64 -D "$CAP/qemu.raw.log" -d guest_errors,cpu_reset \
    -machine virt -display none > "$W/qemu-stub.out" 2>&1 &
STUB_PID=$!
echo "  qemu stub pid=$STUB_PID writing to $CAP/qemu.raw.log"

export LOGAGENT_WORK="$W/agent"
export LOGAGENT_RUN="$RUN"
export LOGAGENT_CAPTURES="$CAP"
export LOGAGENT_CONSOLE="$CAP/serial.log"
export LOGAGENT_LANE_PGID="$W/lane.pgid"
export LOGAGENT_GRADER_REPO="$W/agent/origin.git"

python3 "$HERE/fixtures/fake_lane.py" --captures "$CAP" --pgid-file "$W/lane.pgid" \
    --no-qemu-raw > "$W/fake-lane.out" 2>&1 &
LANE=$!
for _ in $(seq 1 50); do [ -f "$W/lane.pgid" ] && break; sleep 0.1; done

python3 "$HERE/bin/lanesupervisor.py" --work "$LOGAGENT_WORK" --run "$RUN" \
    --captures "$CAP" --console "$CAP/serial.log" --lane-pgid-file "$W/lane.pgid" \
    --handover-wait 8 --poll-s 2 > "$W/supervisor.out" 2>&1
RC=$?
grep -E "^(READY|HANDOVER |HANDOVER-PENDING|LANE-END)" "$W/supervisor.out" | sed 's/^/  /'
echo "  supervisor exit=$RC"

kill -TERM "$STUB_PID" "$LANE" 2>/dev/null || true
sleep 0.5

echo "=== 3. what the forwarder made of it"
Q="$LOGAGENT_WORK/logs/$RUN/qemu.log"
echo "  qemu.raw.log lines: $(wc -l < "$CAP/qemu.raw.log" 2>/dev/null || echo 0)"
echo "  qemu.log lines:     $(wc -l < "$Q" 2>/dev/null || echo 0)"
grep -c " qemu: " "$Q" 2>/dev/null | sed 's/^/  lines carrying QEMU payload: /'
echo "  first three prefixed lines:"
grep " qemu: " "$Q" 2>/dev/null | head -3 | sed 's/^/    /'

echo "=== 4. the check on the lane's own half"
if [ -n "$CHK" ] && [ -f "$CHK" ]; then
  python3 "$CHK" --run-dir "$LOGAGENT_WORK/logs/$RUN" --logs-only 2>&1 | grep -E "qemu|^(PASS|FAIL) CHK"
else
  echo "CHK not set: set CHK=/path/checks/check_logtest.py"
fi

pkill -f "gsi[-]qemu-proof" 2>/dev/null || true
exit 0
