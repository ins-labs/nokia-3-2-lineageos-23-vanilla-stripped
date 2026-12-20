#!/system/bin/sh
# The image has no adbd at all (adbd is in com.android.adbd.capex and never starts in this VM),
# so the guest cannot be asked for a screenshot over adb. The hvc1 root shell and this console
# can still run commands inside the guest, and screencap writes a real PNG of the guest's own
# framebuffer. Carry it out over the console as base64 with explicit markers: toybox here has
# no fold applet, so base64 wraps itself with -w 76.
OUT=/dev/ttyAMA0
say() { echo "$*" > $OUT; }
say "HARNESS-WIN-ENTER uptime=$(cut -d. -f1 /proc/uptime) flag=$([ -f /vendor/etc/harness-win.on ] && echo yes || echo no)"
[ -f /vendor/etc/harness-win.on ] || { say "HARNESS-WIN-OFF"; exit 0; }

i=0
while [ "$i" -lt 1200 ]; do
  [ "$(getprop sys.boot_completed)" = "1" ] && break
  sleep 2
  i=$((i + 2))
done
say "HARNESS-WIN-BOOTED boot_completed=$(getprop sys.boot_completed) waited=${i}s uptime=$(cut -d. -f1 /proc/uptime)"
# Let the UI settle before asking for the page: at boot_completed the launcher is still drawing.
sleep 40
say "HARNESS-WIN-AM $(/system/bin/am start -a android.settings.DEVICE_INFO_SETTINGS 2>&1 | head -2 | tr '\n' ' ')"
sleep 30
say "HARNESS-WIN-SCREENCAP uptime=$(cut -d. -f1 /proc/uptime)"
/system/bin/screencap -p /data/local/tmp/harness-win.png 2>&1
say "HARNESS-WIN-SIZE bytes=$(wc -c < /data/local/tmp/harness-win.png 2>/dev/null)"
say "HARNESS-WIN-SETTINGS-ACTIVITY $(/system/bin/dumpsys activity activities 2>/dev/null | grep -m1 -o 'mResumedActivity[^\n]*' | cut -c1-120)"
say "===WINPNG-BEGIN==="
base64 -w 76 /data/local/tmp/harness-win.png 2>/dev/null > $OUT
say "===WINPNG-END==="
say "HARNESS-WIN-END"
