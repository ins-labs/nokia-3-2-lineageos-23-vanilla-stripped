#!/system/bin/sh
# Prove which boot this is. The host writes a per-run nonce into /vendor/etc/harness-nonce at
# inject time and refuses to accept sys.boot_completed=1 until it has seen this line, so a
# boot_completed left over from an earlier boot can never be attributed to this image, and a
# missing line proves the instrumentation never ran at all.
OUT=/dev/ttyAMA0
say() { echo "$*" > $OUT; }
say "HARNESS-SCRIPT name=harness-ident pid=$$ uid=$(id -u) uptime=$(cut -d. -f1 /proc/uptime)"
say "HARNESS-BOOT-IDENT nonce=$(cat /vendor/etc/harness-nonce 2>/dev/null) uptime=$(cut -d. -f1 /proc/uptime)"
