#!/system/bin/sh
# Hand the second virtio console to a root shell, so a later run can ask this guest
# questions without waiting out a whole pass. The harness pumps typed lines into it
# (scripts/console-tap.py -> /dev/hvc1).
#
# hvc1 is also where the ROM's own logcat-to-serial service would write, but that service
# starts on early-boot, which never fires in this state, so the port is ours alone.

i=0
while [ ! -c /dev/hvc1 ] && [ "$i" -lt 300 ]; do sleep 1; i=$((i + 1)); done
[ -c /dev/hvc1 ] || exit 1
exec /system/bin/sh -i </dev/hvc1 >/dev/hvc1 2>&1
