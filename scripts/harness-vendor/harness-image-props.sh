#!/system/bin/sh
# The image's own identity, printed by the guest, on a service of its own.
#
# This line used to live only in harness-win.sh, forty lines into the capture script: after the
# harness-win.on gate, after the boot_completed wait, after the adb bootstrap and after a /data
# write. On run 50992072790 init started harness-win on late-init at uptime 13.169 and reaped it
# with status 1 at uptime 14.775 - 1.595 s later, five minutes before boot_completed, before its
# first console line. HARNESS-IMAGE-PROPS was therefore never printed, the pass fell back to adb,
# and the adb snapshot is gated on a HARNESS-ADB phase=monitor sample that the same dead script
# prints, so adb was never asked either. The lane then failed identity with an empty device string.
#
# Identity is not a capture result. It must not be able to die with the capture: this script
# reads two things (getprop and one sha256sum) on `boot`, the trigger on which harness-probe
# printed in that same run ("HARNESS-PROBE alive name=harness-probe pid=1142 uid=0 uptime=104"),
# and touches no /data, no logcat and no framework.
#
# One implementation, two triggers: harness-win.sh runs this same script late in the capture as a
# second chance for a boot where this service did not start, so the two markers cannot disagree
# about the values. run-pass.sh reads the last marker in serial.log.
OUT=${HARNESS_CONSOLE:-/dev/ttyAMA0}
BUILD_PROP=${HARNESS_BUILD_PROP:-/system/build.prop}
say() { echo "$*" > "$OUT"; }
# stderr to the console too. A service whose stderr goes nowhere is a service that dies silently:
# run 50992072790 could not say why its capture service exited 1, because init's stdio_to_kmsg is
# not an artifact and no word from that shell reached serial.log or logcat.
#
# Probed first: a redirection error on `exec` is fatal to this image's sh, and a service that dies
# at its first statement is exactly the failure this script was written to end. The console is a
# fixed device, so the probe answers the question the exec asks; if it fails, the reason goes to
# init's stdio_to_kmsg and the marker is still attempted on the console below.
if ( : ) 2>"$OUT"; then
  exec 2>"$OUT"
else
  echo "HARNESS-IMAGE-PROPS-ERRDEST cannot open $OUT for stderr; shell errors on this run stay on init's stdio_to_kmsg" >&2
fi
bp_hash=$(sha256sum "$BUILD_PROP" 2>/dev/null | cut -d' ' -f1)
say "HARNESS-IMAGE-PROPS fingerprint=$(getprop ro.build.fingerprint) id=$(getprop ro.build.id) release=$(getprop ro.build.version.release) buildprop_sha256=${bp_hash:-unreadable} uptime=$(cut -d. -f1 /proc/uptime)"
