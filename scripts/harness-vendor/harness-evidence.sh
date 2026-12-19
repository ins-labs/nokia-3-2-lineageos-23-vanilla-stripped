#!/system/bin/sh
# Dump what this boot cannot say over adb, onto the kernel console the harness captures.
#
# Why this exists: on this VM the flashed GSI never leaves post-fs-data. odsign exits 1
# every five seconds, so early-boot and boot never fire, zygote never starts, and adbd
# (itself an APEX) never appears - which is why there is no logcat over adb. This runs from
# the vendor side, which the harness owns, and writes to /dev/ttyAMA0.
#
# usage: harness-evidence.sh [first_seconds] [second_seconds] [third_seconds]
#
# The first dump must land after apexd finishes activating (guest t~166 on this VM), or every
# APEX path it reads answers "No such file or directory" and says nothing about reachability.

OUT=/dev/ttyAMA0
FIRST=${1:-20}
SECOND=${2:-80}
THIRD=${3:-140}

dump() { # label
  echo "===HARNESS-EVIDENCE-BEGIN $1==="
  echo "--- id"; id
  echo "--- date"; date
  echo "--- build"; getprop ro.system.build.fingerprint; getprop ro.build.fingerprint
  echo "--- boot props"; getprop ro.debuggable; getprop ro.boot.selinux; getprop sys.boot_completed
  echo "--- odsign props"; getprop | grep -i odsign
  echo "--- apex dirs"; ls -l /data/apex/active /data/apex/decompressed 2>&1 | head -40
  echo "--- /data/misc/odsign (recursive, with sizes and times)"; ls -laR /data/misc/odsign 2>&1 | head -80
  # Whether keystore2 was up before odsign asked it for a key. `service check` is the binder
  # registry, init.svc.<name> is init's own view; they answer different questions.
  echo "--- service states"
  for s in keystore2 apexd odsign zygote system_server; do
    echo "service check $s: $(service check "$s" 2>&1)"
    echo "init.svc.$s: $(getprop init.svc.$s)"
  done
  echo "--- odsign.info"; cat /data/misc/odsign/odsign.info 2>&1 | head -20
  # odsign's own words, without logcat in the way: init only records "exited with status 1",
  # so run the binary the same way init does and keep its stderr.
  # Is the library anywhere in the image, or genuinely absent? And what did the linker
  # namespace actually look like when odsign tried to link?
  echo "--- libstatspull"
  ls -l /apex/com.android.os.statsd/lib64/libstatspull.so /system/lib64/libstatspull.so 2>&1
  ls -l /apex/com.android.os.statsd/lib64 2>&1 | head -25
  # Absent from the image, or present but not reachable from a /system/bin binary's linker
  # namespace? Those are different problems with different fixes, so settle which it is.
  echo "--- find libstatspull (scoped to the filesystems that could hold it)"
  find /system /system_ext /product /vendor /apex /data/apex -name 'libstatspull.so' 2>/dev/null | head -20
  echo "--- activated packages (/data/apex/active)"
  ls -l /data/apex/active 2>&1 | head -80
  echo "--- apexd status"; echo "apexd.status=$(getprop apexd.status)"; echo "apex.all_ready=$(getprop apex.all_ready)"
  echo "--- statsd APEX ld.config"
  ls -l /apex/com.android.os.statsd/etc/ld.config.txt 2>&1
  cat /apex/com.android.os.statsd/etc/ld.config.txt 2>&1 | head -60
  echo "--- ldd /system/bin/odsign"
  ldd /system/bin/odsign 2>&1 | head -40
  echo "--- ld.config for /system/bin"
  ls -l /system/etc/ld.config*.txt 2>&1
  for f in /system/etc/ld.config*.txt; do
    [ -f "$f" ] || continue
    echo "== $f statsd stanzas"; grep -n -i -B2 -A8 'statsd' "$f" 2>/dev/null | head -50
  done
  echo "--- odsign binary"; ls -l /system/bin/odsign 2>&1
  echo "--- apex mounts"; ls /apex 2>&1 | head -80; echo "ro.apex.updatable=$(getprop ro.apex.updatable)"
  # apexd says it activated 56 packages, yet /apex shows only the bootstrap set. Either the
  # mounts are in a namespace this process cannot see, or apexd's activation did not reach
  # them. These four reads separate those two.
  echo "--- apex-info-list (what apexd thinks is active)"
  grep -o '<apex name="[^"]*"' /apex/apex-info-list.xml 2>&1 | head -60
  echo "--- apex-info-list statsd"; grep -o '<apex name="com.android.os.statsd"[^>]*' /apex/apex-info-list.xml 2>&1 | head -3
  echo "--- /system/apex contents"; ls -l /system/apex 2>&1 | head -80; echo "count=$(ls /system/apex 2>/dev/null | wc -l)"
  echo "--- /data/apex/active"; ls -l /data/apex/active 2>&1 | head -80; echo "capex: $(ls -l /data/apex/active/*.capex 2>/dev/null | wc -l)"
  # The success line is a summary; the reason it did not stick is an error beside it.
  echo "--- apexd errors"
  logcat -d -b all -v threadtime 2>&1 | grep -iE 'apexd.*(fail|error|cannot|no space|denied|enospc|mount)' | head -60
  echo "--- apex mount count"; echo "mount-grep-apex=$(mount 2>&1 | grep -c apex)"
  echo "--- mountinfo apex mounts (this process)"; grep -a ' /apex' /proc/self/mountinfo 2>&1 | head -30
  # init's own view: a service inherits the namespace of the moment it was forked, so this is
  # the only way to tell "the APEX is not mounted" from "I am looking from a stale namespace".
  echo "--- mountinfo apex mounts (pid 1)"; grep -a ' /apex' /proc/1/mountinfo 2>&1 | head -30
  echo "--- init root apex"; ls /proc/1/root/apex 2>&1 | head -60
  echo "--- init root statsd lib"; ls -l /proc/1/root/apex/com.android.os.statsd/lib64/libstatspull.so 2>&1
  echo "--- apex-info-list count"; grep -c '<apex ' /apex/apex-info-list.xml 2>&1; grep -o 'name="[^"]*"' /apex/apex-info-list.xml 2>&1 | head -60
  echo "--- linkerconfig"; ls -l /linkerconfig/ld.config.txt 2>&1; grep -n -i -A6 'statsd' /linkerconfig/ld.config.txt 2>&1 | head -30
  echo "--- odsign by hand (verify)"
  /apex/com.android.art/bin/odsign --verify-only 2>&1 | head -30; echo "rc=$?"
  echo "--- odsign by hand (sign)"
  /apex/com.android.art/bin/odsign 2>&1 | head -30; echo "rc=$?"
  # The odsign tag, by tag and not by tailing a mixed stream: the getprop AVC audit lines
  # flood a tail and push odsign's own words out of it. Not capped on purpose.
  echo "--- logcat, odsign tag only"
  logcat -d -b all -v threadtime -s odsign 2>&1
  echo "--- logcat, apexd/keystore2 tags"
  logcat -d -b all -v threadtime -s apexd keystore2 keymint 2>&1 | head -200
  echo "--- fs-verity (dmesg)"
  dmesg 2>&1 | grep -i -E 'fs-verity|fsverity|verity' | head -60
  echo "--- fs-verity (logcat)"
  logcat -d -b all -v threadtime 2>&1 | grep -i -E 'fs-verity|fsverity|verity' | head -60
  echo "--- logcat filtered"
  logcat -d -b all -v threadtime 2>&1 | grep -iE 'odsign|apex|keystore|keymint|gatekeeper|avc: *denied|zygote|system_server|FATAL|crash_dump|installd|dexopt' | tail -500
  echo "--- logcat tail"
  logcat -d -b all -v threadtime 2>&1 | tail -400
  echo "--- dmesg tail"
  dmesg 2>&1 | tail -300
  echo "===HARNESS-EVIDENCE-END $1==="
}

sleep "$FIRST"
exec >"$OUT" 2>&1
dump first
sleep $((SECOND - FIRST))
dump second
sleep $((THIRD - SECOND))
dump third
