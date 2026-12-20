#!/system/bin/sh
# Fixed read-only requests for the disposable QMP lane. Never execute console text.
[ -f /vendor/etc/harness-input-observe.on ] || exit 0
[ -c /dev/hvc1 ] || exit 1
while IFS= read -r request; do
  case "$request" in QMP_INPUT_BEFORE|QMP_INPUT_AFTER) ;; *) continue ;; esac
  echo "===${request}_BEGIN==="
  echo "uptime=$(cut -d. -f1 /proc/uptime) system_server=$(pidof system_server)"
  echo '--- guest load, memory and active processes ---'
  cat /proc/loadavg
  grep -E '^(MemTotal|MemAvailable|SwapTotal|SwapFree):' /proc/meminfo
  timeout 5 /system/bin/top -b -n 2 -d 1 -m 5 -o PID,%CPU,RES,NAME
  echo "guest_top_rc=$?"
  echo '--- Android developer and debugging state (read-only) ---'
  for key in development_settings_enabled adb_enabled adb_wifi_enabled device_provisioned; do
    value=$(timeout 3 /system/bin/settings get global "$key" 2>&1)
    rc=$?
    echo "$key=$value (rc=$rc)"
  done
  value=$(timeout 3 /system/bin/settings --user 0 get secure user_setup_complete 2>&1)
  rc=$?
  echo "user_setup_complete=$value (rc=$rc)"
  for key in ro.debuggable ro.adb.secure ro.boot.insecure_adb persist.adb.tradeinmode persist.sys.usb.config sys.usb.config sys.usb.state init.svc.adbd; do
    echo "[$key]: [$(/system/bin/getprop "$key")]"
  done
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
