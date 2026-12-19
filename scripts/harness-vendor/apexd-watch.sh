#!/system/bin/sh
# Sample apexd.status every five seconds for the first seven minutes of the boot.
#
# Three dump passes sixty seconds apart cannot tell a value that was never set from one that
# appeared and was replaced. This samples often enough to see every transition, and prints to the
# console so the sequence is in the artifact and on the live branch as it happens.
OUT=/dev/ttyAMA0
i=0
while [ $i -lt 84 ]; do
  t=$(cut -d. -f1 /proc/uptime 2>/dev/null)
  echo "APEXD-WATCH t=$t apexd.status=[$(getprop apexd.status)] init.svc.apexd=[$(getprop init.svc.apexd)] apex.all_ready=[$(getprop apex.all_ready)]" > $OUT
  i=$((i + 1))
  sleep 5
done
echo "APEXD-WATCH done at t=$(cut -d. -f1 /proc/uptime)" > $OUT
