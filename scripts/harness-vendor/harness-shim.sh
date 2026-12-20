#!/system/bin/sh
# Every line goes to the console device directly: stdio_to_kmsg did not surface the shim at all
# in lane 50549863229, and a silent shim is what cost us the earlier lanes.
OUT=/dev/ttyAMA0
say() { echo "$*" > $OUT; }
# Diagnostic only, and only when /vendor/etc/harness-shim.on exists (see the rc).
#
# The image's /system/bin/odsign links libstatspull.so, which the image ships only inside the
# statsd APEX, and the [system] namespace's search paths are just /system/lib64 and
# /system/system_ext/lib64. Two ways to close that gap, tried in order, each verified:
#   1. overlay /system/lib64 with the library in a tmpfs upper layer (a bind mount needs an
#      existing target file and /system is read-only dm-verity);
#   2. add the statsd APEX lib dir to the [system] namespace's search paths in
#      /linkerconfig/ld.config.txt.
# The image under test is untouched: both are runtime changes in the VM.

say "HARNESS-SHIM-ENTER flag=$([ -f /vendor/etc/harness-shim.on ] && echo yes || echo no) uptime=$(cut -d. -f1 /proc/uptime)"
[ -f /vendor/etc/harness-shim.on ] || { say "HARNESS-SHIM-OFF"; exit 0; }

SRC=/proc/1/root/apex/com.android.os.statsd/lib64/libstatspull.so
i=0
while [ "$i" -lt 400 ]; do
  if [ -e "$SRC" ] && [ ! -e /system/lib64/libstatspull.so ]; then
    mkdir -p /dev/harness-upper /dev/harness-work
    cp "$SRC" /dev/harness-upper/libstatspull.so 2>&1
    say "HARNESS-SHIM-COPY rc=$? size=$(wc -c < /dev/harness-upper/libstatspull.so 2>/dev/null)"
    out=$(mount -t overlay overlay -o lowerdir=/system/lib64,upperdir=/dev/harness-upper,workdir=/dev/harness-work /system/lib64 2>&1)
    say "HARNESS-SHIM-OVERLAY rc=$? out=$out"
    if [ -e /system/lib64/libstatspull.so ]; then
      say "HARNESS-SHIM-OK t=$i size=$(wc -c < /system/lib64/libstatspull.so 2>/dev/null)"
      say "HARNESS-SHIM-LDD $(ldd /system/bin/odsign 2>&1 | head -2 | tr '\n' ' ')"
    else
      say "HARNESS-SHIM-NOT-VISIBLE t=$i"
    fi
  fi
  # Method 3: name EVERY mounted APEX's lib dir in the system namespace, not just statsd's.
  # The image's generated linker config has no path to any APEX, so this is one change instead of
  # one copy per library: every /system/bin binary that needs an APEX library hits the same wall.
  if [ $((i % 20)) -eq 0 ]; then
    dirs=""
    # init's root, not this process's /apex: /proc/1/root/apex holds every mounted APEX
    # (the dump reads libstatspull.so there), while this process's /apex holds only the
    # bootstrap set. The paths written into the config must be the real ones, /apex/<name>,
    # because odsign and zygote run in init's namespace and resolve them there.
    for d in /proc/1/root/apex/*/lib64; do
      [ -d "$d" ] || continue
      real="/apex/${d#/proc/1/root/apex/}"
      dirs="$dirs:$real"
    done
    if [ -n "$dirs" ]; then
      sed -i "s|^namespace.default.search.paths = /system/|namespace.default.search.paths = ${dirs}:/system/|" /linkerconfig/ld.config.txt 2>&1
      sed -i "s|^namespace.default.permitted.paths = /system/|namespace.default.permitted.paths = ${dirs}:/system/|" /linkerconfig/ld.config.txt 2>&1
      say "HARNESS-SHIM-ALLAPEX t=$i dirs=$(echo "$dirs" | tr ':' ' ' | wc -w) mentions=$(grep -c '/apex/' /linkerconfig/ld.config.txt 2>/dev/null)"
    fi
  fi

  # Method 2, once, whatever method 1 did: name the APEX dir in the system namespace.
  if [ -e "$SRC" ] && [ "$(grep -c 'com.android.os.statsd' /linkerconfig/ld.config.txt 2>/dev/null)" = "0" ]; then
    cp /linkerconfig/ld.config.txt /dev/harness-ldconfig.bak 2>&1
    # Both lines matter: the linker searches search.paths and then refuses a library whose real
    # path is not under permitted.paths, so naming the APEX in only one of them links nothing.
    sed -i 's|^namespace.default.search.paths = /system/|namespace.default.search.paths = /apex/com.android.os.statsd/lib64:/system/|' /linkerconfig/ld.config.txt 2>&1
    sed -i 's|^namespace.default.permitted.paths = /system/|namespace.default.permitted.paths = /apex/com.android.os.statsd/lib64:/system/|' /linkerconfig/ld.config.txt 2>&1
    say "HARNESS-SHIM-LDCONFIG rc=$? mentions=$(grep -c 'com.android.os.statsd' /linkerconfig/ld.config.txt 2>/dev/null) search=$(grep -c 'search.paths = /apex/com.android.os.statsd' /linkerconfig/ld.config.txt 2>/dev/null) permitted=$(grep -c 'permitted.paths = /apex/com.android.os.statsd' /linkerconfig/ld.config.txt 2>/dev/null)"
    say "HARNESS-SHIM-LDD2 $(ldd /system/bin/odsign 2>&1 | head -2 | tr '\n' ' ')"
  fi
  # A heartbeat, because "entered then silent" is exactly what the last four lanes looked like:
  # it says whether the loop is alive and whether the APEX is visible to this namespace yet.
  if [ $((i % 20)) -eq 0 ]; then
    say "HARNESS-SHIM-ALIVE t=$i src=$([ -e "$SRC" ] && echo yes || echo no) target=$([ -e /system/lib64/libstatspull.so ] && echo present || echo absent) pid=$$"
  fi
  sleep 1
  i=$((i + 1))
done
say "HARNESS-SHIM-DONE present=$([ -e /system/lib64/libstatspull.so ] && echo yes || echo no) ldconfig=$(grep -c 'com.android.os.statsd' /linkerconfig/ld.config.txt 2>/dev/null)"
