#!/system/bin/sh
# Fixed read-only requests for the disposable QMP lane. Never execute console text.
[ -f /vendor/etc/harness-input-observe.on ] || exit 0
[ -c /dev/hvc1 ] || exit 1
while IFS= read -r request; do
  case "$request" in QMP_INPUT_BEFORE|QMP_INPUT_AFTER) ;; *) continue ;; esac
  echo "===${request}_BEGIN==="
  echo "uptime=$(cut -d. -f1 /proc/uptime) system_server=$(pidof system_server)"
  echo '--- /proc/bus/input/devices ---'
  cat /proc/bus/input/devices
  echo '--- getevent -pl ---'
  timeout 4 /system/bin/getevent -pl
  echo "getevent_rc=$?"
  echo '--- dumpsys input ---'
  timeout 4 /system/bin/dumpsys input
  echo "dumpsys_input_rc=$?"
  echo '--- HID kernel messages ---'
  dmesg | grep -iE 'usbhid|qemu.*tablet|virtio.*input' | tail -32
  echo "===${request}_END==="
done </dev/hvc1 >/dev/hvc1 2>&1
