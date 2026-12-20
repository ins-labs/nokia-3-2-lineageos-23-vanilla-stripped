#!/system/bin/sh
# Opt-in, read-only guest logs over the local virtio console. No debugging state changes.
[ -f /vendor/etc/harness-live-logcat.on ] || exit 0
n=0
while [ ! -c /dev/hvc1 ] && [ "$n" -lt 20 ]; do sleep 1; n=$((n + 1)); done
[ -c /dev/hvc1 ] || exit 1
/system/bin/logcat -b all -v threadtime 2>&1 |
  while IFS= read -r line; do printf 'HARNESS-LIVE-LOGCAT %s\n' "$line"; done > /dev/hvc1
