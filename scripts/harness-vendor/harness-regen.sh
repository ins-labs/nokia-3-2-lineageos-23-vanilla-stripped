#!/system/bin/sh
# The image's generated linker config names only the 12 bootstrap APEXes (91363 bytes, 136
# /apex/ mentions, zero for com.android.os.statsd) while the base VM on this same system
# generates 252384 bytes with 756 mentions and 210 for statsd. apexd in this VM finishes
# activation late - "Marking APEXd as ready" lands at guest t=222 - so init's last
# linkerconfig run (t=73) happened before the APEXes were mounted, and nothing regenerates it
# afterwards. This asks the same generator to run again, once, at the moment apexd is ready,
# and reports what it produced.
#
# Run through nsenter -t 1 -m (see the rc): linkerconfig reads the mounted APEXes and
# /apex/apex-info-list.xml, and a service forked by init sees only the bootstrap set.
OUT=/dev/ttyAMA0
say() { echo "$*" > $OUT; }
say "HARNESS-REGEN-ENTER uptime=$(cut -d. -f1 /proc/uptime) flag=$([ -f /vendor/etc/harness-regen.on ] && echo yes || echo no)"
[ -f /vendor/etc/harness-regen.on ] || { say "HARNESS-REGEN-OFF"; exit 0; }

# Wait for the mounts, not for the property: in the untouched image apexd sits at
# "activated" and never reaches "ready", while the APEXes are already mounted by t~100
# (the shim counted 80 lib dirs through /proc/1/root at that point). Forty dirs is well past
# the 12 bootstrap ones and is the state this regeneration needs.
i=0
while [ "$i" -lt 600 ]; do
  [ "$(getprop apexd.status)" = "ready" ] && break
  dirs=$(ls -d /proc/1/root/apex/*/lib64 2>/dev/null | wc -l)
  [ "$dirs" -ge 40 ] && break
  sleep 2
  i=$((i + 2))
done
say "HARNESS-REGEN-READY status=$(getprop apexd.status) waited=${i}s apexdirs=$(ls -d /proc/1/root/apex/*/lib64 2>/dev/null | wc -l)"
say "HARNESS-REGEN-BEFORE bytes=$(wc -c < /linkerconfig/ld.config.txt 2>/dev/null) mentions=$(grep -c '/apex/' /linkerconfig/ld.config.txt 2>/dev/null) statsd=$(grep -c 'com.android.os.statsd' /linkerconfig/ld.config.txt 2>/dev/null)"

for b in /apex/com.android.runtime/bin/linkerconfig /system/bin/linkerconfig; do
  [ -x "$b" ] || continue
  say "HARNESS-REGEN-BIN $b"
  out=$("$b" --target /linkerconfig 2>&1)
  rc=$?
  say "HARNESS-REGEN-RUN rc=$rc out=$(printf '%s' "$out" | head -3 | tr '\n' ' ')"
  break
done

say "HARNESS-REGEN-AFTER bytes=$(wc -c < /linkerconfig/ld.config.txt 2>/dev/null) mentions=$(grep -c '/apex/' /linkerconfig/ld.config.txt 2>/dev/null) statsd=$(grep -c 'com.android.os.statsd' /linkerconfig/ld.config.txt 2>/dev/null)"
say "HARNESS-REGEN-LDD-ODSIGN $(ldd /system/bin/odsign 2>&1 | head -2 | tr '\n' ' ')"
say "HARNESS-REGEN-LDD-ZYGOTE $(ldd /system/bin/app_process64 2>&1 | head -3 | tr '\n' ' ')"
# zygote is already in its restart loop by now; a fresh start picks the new config up.
say "HARNESS-REGEN-RESTART $(setprop ctl.restart zygote 2>&1; echo rc=$?)"
say "HARNESS-REGEN-END"
