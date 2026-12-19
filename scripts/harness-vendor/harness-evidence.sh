#!/system/bin/sh
# Dump what this boot cannot say over adb, onto the kernel console the harness captures.
#
# Why this exists: on this VM the flashed GSI never leaves post-fs-data. odsign exits 1
# every five seconds, so early-boot and boot never fire, zygote never starts, and adbd
# (itself an APEX) never appears - which is why there is no logcat over adb. This runs from
# the vendor side, which the harness owns, and writes to /dev/ttyAMA0.
#
# usage: harness-evidence.sh [first_seconds] [second_seconds] [third_seconds]

OUT=/dev/ttyAMA0
FIRST=${1:-60}
SECOND=${2:-120}
THIRD=${3:-240}

dump() { # label
  echo "===HARNESS-EVIDENCE-BEGIN $1==="
  echo "--- id"; id
  echo "--- date"; date
  echo "--- build"; getprop ro.system.build.fingerprint; getprop ro.build.fingerprint
  echo "--- boot props"; getprop ro.debuggable; getprop ro.boot.selinux; getprop sys.boot_completed
  echo "--- odsign props"; getprop | grep -i odsign
  echo "--- apex dirs"; ls -l /data/apex/active /data/apex/decompressed 2>&1 | head -40
  echo "--- /data/misc/odsign"; ls -lR /data/misc/odsign 2>&1 | head -40
  echo "--- odsign.info"; cat /data/misc/odsign/odsign.info 2>&1 | head -20
  # odsign's own words, without logcat in the way: init only records "exited with status 1",
  # so run the binary the same way init does and keep its stderr.
  echo "--- odsign by hand (verify)"
  /apex/com.android.art/bin/odsign --verify-only 2>&1 | head -30; echo "rc=$?"
  echo "--- odsign by hand (sign)"
  /apex/com.android.art/bin/odsign 2>&1 | head -30; echo "rc=$?"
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
