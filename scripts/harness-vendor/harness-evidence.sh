#!/system/bin/sh
# Timing wrapper for the evidence dump.
#
# A service inherits the mount namespace of the moment init forks it. Started from late-init
# that is guest t~12, before apexd mounts anything, so a dump taken there reads /apex as it was
# at boot and reports "no statsd APEX" for a namespace reason, not a guest reason. Two earlier
# attempts at a late trigger failed: `on property:apexd.status=activated` never fires on this
# image (init logged 'Wait for property apexd.status=activated took 32618ms' and nothing set
# it), and sys.boot_completed never fires here either. So take the dump from init's own
# namespace instead of guessing a trigger: nsenter -t 1 -m.
#
# usage: harness-evidence.sh [first] [second] [third] [fourth]
#
# The fourth pass is late on purpose: apexd rewrites /linkerconfig/ld.config.txt around the
# moment it finishes activating, and the first three passes can all land before that rewrite.

FIRST=${1:-20}
SECOND=${2:-80}
THIRD=${3:-140}
FOURTH=${4:-300}

pass() { # label
  if nsenter -t 1 -m -- /system/bin/sh /vendor/etc/harness-dump.sh "$1" 2>/dev/null; then
    return 0
  fi
  echo "HARNESS-NSENTER-FAILED $1"
  /system/bin/sh /vendor/etc/harness-dump.sh "$1"
}

sleep "$FIRST"
pass first
sleep $((SECOND - FIRST))
pass second
sleep $((THIRD - SECOND))
pass third
sleep $((FOURTH - THIRD))
pass fourth
