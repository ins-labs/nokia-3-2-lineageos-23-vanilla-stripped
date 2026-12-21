#!/system/bin/sh
# Opt-in, read-only guest logs over the local virtio console. No debugging state changes.
[ -f /vendor/etc/harness-live-logcat.on ] || exit 0
n=0
while [ ! -c /dev/hvc1 ] && [ "$n" -lt 20 ]; do sleep 1; n=$((n + 1)); done
[ -c /dev/hvc1 ] || exit 1
# A single logcat process died about 110s into run 50707537548 and the stream never came back,
# which is why that run has no tombstone: the crash happened at t=833 with nothing recording it.
# Restart the reader instead of trusting one process to outlive a logd or framework restart, and
# say in the stream when it restarted so a gap is visible rather than silent.
while :; do
  started=$(cut -d. -f1 /proc/uptime)
  printf 'HARNESS-LIVE-LOGCAT ---- stream start uptime=%s ----\n' "$started" > /dev/hvc1
  /system/bin/logcat -b all -v threadtime 2>&1 |
    while IFS= read -r line; do printf 'HARNESS-LIVE-LOGCAT %s\n' "$line"; done > /dev/hvc1
  printf 'HARNESS-LIVE-LOGCAT ---- stream ended uptime=%s, restarting ----\n' "$(cut -d. -f1 /proc/uptime)" > /dev/hvc1
  sleep 3
done
