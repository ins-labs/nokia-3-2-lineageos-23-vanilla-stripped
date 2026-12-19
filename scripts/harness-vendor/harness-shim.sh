#!/system/bin/sh
# Diagnostic only, and only when /vendor/etc/harness-shim.on exists (see the rc).
#
# libstatspull.so lives in the statsd APEX payload, and a /system/bin binary cannot see it
# because /linkerconfig/ld.config.txt names no search path for that APEX. Put the library where
# the default namespace already looks. A bind mount needs an existing target file and /system is
# read-only dm-verity, so the writable route is an overlay of /system/lib64 with the library in
# the upper layer. The image under test is untouched: this is a runtime mount in the VM.
#
# Every step prints, because a shim that fails silently looks exactly like a shim that worked
# and a linker that ignored it.

echo "HARNESS-SHIM-ENTER flag=$([ -f /vendor/etc/harness-shim.on ] && echo yes || echo no) uptime=$(cut -d. -f1 /proc/uptime)"
[ -f /vendor/etc/harness-shim.on ] || { echo "HARNESS-SHIM-OFF"; exit 0; }

SRC=/apex/com.android.os.statsd/lib64/libstatspull.so
i=0
while [ "$i" -lt 420 ]; do
  if [ -e "$SRC" ] && [ ! -e /system/lib64/libstatspull.so ]; then
    mkdir -p /dev/harness-upper /dev/harness-work
    cp "$SRC" /dev/harness-upper/libstatspull.so 2>&1
    echo "HARNESS-SHIM-COPIED rc=$? size=$(wc -c < /dev/harness-upper/libstatspull.so 2>/dev/null)"
    out=$(mount -t overlay overlay -o lowerdir=/system/lib64,upperdir=/dev/harness-upper,workdir=/dev/harness-work /system/lib64 2>&1)
    echo "HARNESS-SHIM-OVERLAY rc=$? out=$out"
    if [ -e /system/lib64/libstatspull.so ]; then
      echo "HARNESS-SHIM-OK t=$i size=$(wc -c < /system/lib64/libstatspull.so 2>/dev/null)"
    else
      echo "HARNESS-SHIM-NOT-VISIBLE t=$i"
    fi
  fi
  sleep 1
  i=$((i + 1))
done
echo "HARNESS-SHIM-DONE present=$([ -e /system/lib64/libstatspull.so ] && echo yes || echo no)"
