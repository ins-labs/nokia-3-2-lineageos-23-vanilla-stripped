#!/system/bin/sh
# Deliberately trivial, started from the same trigger as the real capture. If this prints and
# the capture does not, init runs services from this rc and the capture is what is broken; if
# neither prints, the rc, the trigger or the exec is the fault.
OUT=/dev/ttyAMA0
say() { echo "$*" > $OUT; }
say "HARNESS-PROBE alive name=harness-probe pid=$$ uid=$(id -u) uptime=$(cut -d. -f1 /proc/uptime)"
