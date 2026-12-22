#!/bin/sh
# Versioned guest probe. Source: evidence-probe-live-cmd-214.txt
# sha256 88883e97e4e9a8d52b88cebf5392efc2576b4f9e7d6732aea58f457a5086f051
# Do not replace with live-cmd-179 (grep focused | head -6).
set -u
out=${1:-/data/local/tmp/probe.txt}
feed_size() { wc -c <"$1" 2>/dev/null || echo 0; }
{
  echo "PROBE-START"
  uptime || echo 0
  dumpsys input 2>/dev/null | grep -A4 FocusedWindows: || echo 0
  dumpsys activity activities 2>/dev/null | grep topResumedActivity || echo 0
  screencap -p /data/local/tmp/frame.png || echo 0
  wc -c /data/local/tmp/frame.png || echo 0
  sha256sum /data/local/tmp/frame.png || echo 0
  ls -lt /data/anr/ 2>/dev/null | head -3 || echo 0
  pidof com.android.phone || echo 0
  pidof system_server || echo 0
  logcat -d -b events 2>/dev/null | grep -i am_anr | tail -3 || echo 0
  mount | grep -E 'binder|ashmem' || echo 0
  zcat /proc/config.gz 2>/dev/null | grep CONFIG_ANDROID_BINDERFS || echo 0
  echo "PROBE-END bytes=$(feed_size /data/local/tmp/frame.png)"
} >"$out" 2>&1
feed_size "$out"
