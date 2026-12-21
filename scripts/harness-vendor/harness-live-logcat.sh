#!/system/bin/sh
# Stream the guest's own logcat to the console the pass records. Two measured lessons are built in.
#
# 1. One logcat process died about 110 seconds into run 50707537548 and the stream never came
#    back, so the zygote crash at t=833 has no logcat record at all. Restart it in a loop and say
#    in the stream when it restarted, so a gap is visible instead of silent.
# 2. Forwarding every line with one printf per line put our own writer on a vCPU while the
#    framework was starting: the watchdog's NMI dump in that run caught Comm: printf on cpu 0 and
#    Comm: getprop on cpu 1, two of four vCPUs, at the moment it fired. So logd writes the full
#    log straight to a guest file with its own rotation, and the console only carries a filtered
#    tail of it until the guest has booted. Nothing of ours spins at log-line rate during boot.
LOG=/data/local/tmp/harness-logcat.txt
# What matters during boot: crashes, the watchdog, and the boot/odsign markers.
PAT='FATAL EXCEPTION|ANR in|am_anr|am_crash|Watchdog|watchdog|>>> |DEBUG|SIGABRT|SIGSEGV|SIGILL|lowmemorykiller|odsign|bootanim|Boot is finished|SystemServer|system_server'

booted() { [ "$(getprop sys.boot_completed)" = "1" ]; }

# The full log stays in the guest whatever happens to the console: logd writes it, we do not.
/system/bin/logcat -b all -v threadtime -f "$LOG" -r 2048 -n 8 >/dev/null 2>&1 &

while :; do
  printf 'HARNESS-LIVE-LOGCAT ---- stream start uptime=%s boot_completed=%s mode=%s ----\n' \
    "$(cut -d. -f1 /proc/uptime)" "$(getprop sys.boot_completed)" \
    "$(booted && echo full || echo filtered)" > /dev/hvc1
  if booted; then
    /system/bin/logcat -b all -v threadtime 2>&1 |
      while IFS= read -r line; do printf 'HARNESS-LIVE-LOGCAT %s\n' "$line"; done > /dev/hvc1
  else
    # Filtered, and it re-checks for boot every 200 lines so the full stream takes over as soon
    # as the guest is up rather than waiting for this stream to die.
    /system/bin/logcat -b all -v threadtime 2>&1 | /system/bin/grep -aE "$PAT" |
      while IFS= read -r line; do
        printf 'HARNESS-LIVE-LOGCAT %s\n' "$line"
        n=$((n + 1))
        [ $((n % 200)) -eq 0 ] && booted && break
      done > /dev/hvc1
  fi
  printf 'HARNESS-LIVE-LOGCAT ---- stream ended uptime=%s, restarting ----\n' "$(cut -d. -f1 /proc/uptime)" > /dev/hvc1
  sleep 3
done
