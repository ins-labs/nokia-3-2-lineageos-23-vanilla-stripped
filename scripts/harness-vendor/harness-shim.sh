#!/system/bin/sh
# Diagnostic only, and only when /vendor/etc/harness-shim.on exists (see the rc).
#
# libstatspull.so lives in the statsd APEX payload but a /system/bin binary cannot see it.
# Bind it where the system namespace does look, as soon as the APEX is mounted, and keep
# re-binding for a while so odsign's five-second retries eventually get a linkable binary.
# The image under test is untouched: this is a runtime mount in the VM.

[ -f /vendor/etc/harness-shim.on ] || exit 0
echo "HARNESS-SHIM-STARTED"
i=0
while [ "$i" -lt 400 ]; do
  if [ -e /apex/com.android.os.statsd/lib64/libstatspull.so ]; then
    if [ ! -e /system/lib64/libstatspull.so ]; then
      if mount --bind /apex/com.android.os.statsd/lib64/libstatspull.so /system/lib64/libstatspull.so 2>/dev/null; then
        echo "HARNESS-SHIM-BOUND t=$i"
      else
        echo "HARNESS-SHIM-BIND-FAILED t=$i"
      fi
    fi
  fi
  sleep 1
  i=$((i + 1))
done
echo "HARNESS-SHIM-DONE"
