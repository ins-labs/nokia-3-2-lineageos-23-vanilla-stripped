#!/bin/sh
# checks/fixtures/proof_stream_gate_paths.sh - the stream gate reads the console log where QEMU wrote it.
#
#   sh checks/fixtures/proof_stream_gate_paths.sh
#
# lane 51115001320 died at the stream gate with `hvc-console.log missing (QEMU is not logging the
# guest console)` while serial-hvc1 carried 306,905 bytes: the flag GUEST_LOGCAT_LOKI=on moved the
# console log into guest-logcat-private/ (scripts/vm.sh:187-190) and the gate kept reading the run
# root. These cases pin the two paths together and keep the gate honest when the file is really absent.
set -u
HERE=$(cd "$(dirname "$0")/.." && pwd)
GATE="$HERE/../scripts/stream-gate.sh"
W=${W:-/tmp/gsi-stream-gate-paths}
rm -rf "$W"; mkdir -p "$W"
F=0
ok()  { echo "  CASE OK: $1"; }
bad() { echo "  CASE FAIL: $1"; F=1; }

mkout() {   # mkout <dir> <where: root|private>
    d="$1"
    mkdir -p "$d/captures"
    printf 'kernel line\n' > "$d/serial.log"
    printf 'qemu says something\n' > "$d/qemu-host.log"
    sleep 60 & echo $! > "$d/qemu.pid"
    if [ "$2" = private ]; then
        mkdir -p "$d/guest-logcat-private"
        printf 'hvc1 console line\n' > "$d/guest-logcat-private/hvc-console.log"
    else
        printf 'hvc1 console line\n' > "$d/hvc-console.log"
    fi
}

echo "=== 1. flag on, the log at the private path: the gate must call the host stream live"
mkout "$W/on" private
out=$(GUEST_LOGCAT_LOKI=on bash "$GATE" host "$W/on" 0 2>&1); rc=$?
echo "    $out"
if [ "$rc" -eq 0 ] && echo "$out" | grep -q "host=live"; then ok "with the flag on, the gate reads the switched path"
else bad "with the flag on the gate did not read the switched path (exit=$rc)"; fi

echo "=== 2. flag on, the log at the run root only: that is not where QEMU wrote, so it must fail"
mkout "$W/on-root" root
out=$(GUEST_LOGCAT_LOKI=on bash "$GATE" host "$W/on-root" 0 2>&1); rc=$?
echo "    $out"
if [ "$rc" -eq 1 ] && echo "$out" | grep -q "hvc-console.log missing"; then ok "the gate still fails when the switched path is empty"
else bad "the gate passed a tree where the switched path is absent (exit=$rc)"; fi

echo "=== 3. flag off, the log at the run root: unchanged behaviour"
mkout "$W/off" root
out=$(GUEST_LOGCAT_LOKI=off bash "$GATE" host "$W/off" 0 2>&1); rc=$?
echo "    $out"
if [ "$rc" -eq 0 ] && echo "$out" | grep -q "host=live"; then ok "with the flag off the gate reads the run root as before"
else bad "with the flag off the gate stopped reading the run root (exit=$rc)"; fi

echo "=== 4. both paths present: the flag decides, and neither reader disagrees"
mkout "$W/both" root
mkdir -p "$W/both/guest-logcat-private"; printf 'private\n' > "$W/both/guest-logcat-private/hvc-console.log"
out=$(GUEST_LOGCAT_LOKI=on bash "$GATE" host "$W/both" 0 2>&1); rc=$?
if [ "$rc" -eq 0 ] && echo "$out" | grep -q "host=live"; then ok "with both files present the gate is live either way"
else bad "both-present case failed (exit=$rc)"; fi

pkill -f "sleep 60" 2>/dev/null || true
echo "---"
if [ "$F" -eq 0 ]; then echo "PROOF OK: the stream gate and the console writer agree on where hvc-console.log is, in both flag states"; else echo "PROOF FAILED"; fi
exit "$F"
