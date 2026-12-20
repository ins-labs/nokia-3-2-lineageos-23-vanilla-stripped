#!/system/bin/sh
# Explicit disposable lane option only. A reboot with erased userdata and the option off restores defaults.
[ -f /vendor/etc/harness-perf-display.on ] || exit 0
say() { printf '%s\n' "$*" > /dev/ttyAMA0; }
for round in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20 21 22 23 24; do
  if timeout 4 /system/bin/wm size >/dev/null 2>&1; then
    if timeout 4 /system/bin/wm size 1024x600 && timeout 4 /system/bin/wm density 160; then
      size=$(timeout 4 /system/bin/wm size | tr '\n' ';')
      density=$(timeout 4 /system/bin/wm density | tr '\n' ';')
      say "HARNESS-PERF-DISPLAY uptime=$(cut -d. -f1 /proc/uptime) boot_completed=$(getprop sys.boot_completed) size=[$size] density=[$density]"
      exit 0
    fi
    say "HARNESS-PERF-DISPLAY apply-failed attempt=$round"
  fi
  sleep 15
done
say 'HARNESS-PERF-DISPLAY not-applied (WindowManager unavailable or refused)'
