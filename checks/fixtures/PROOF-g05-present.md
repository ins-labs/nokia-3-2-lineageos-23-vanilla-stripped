# PROOF: CHK-G05-PRESENT

A10 is "G-05 winning config present in every non-ablation lane (statsd-only LD_LIBRARY_PATH + `ro.vndk.version=34`)", decided pre-dispatch. The check reads the files a dispatch resolves to: the workflow's two inputs and their defaults, `strip.sh`'s injected libraries, `run-pass.sh`'s VNDK write, and the vendor rc `lib.sh` installs. Each case weakens one piece of the config, or makes the ablation the default.

Run on 2026-12-22 with `bash checks/fixtures/proof_g05_present.sh` on this tree; the output is the check's own, pasted whole.

```
--- pass-workflow
    vndk:        input default '34', winning '34'
    inject:      input default 'copy', winning 'copy', libraries libstatspull.so, libstatssocket.so
    ld_library:  scripts/harness-vendor/zz-harness-serial.rc -> /apex/com.android.os.statsd/lib64 (statsd-only)
    NOTE CHK-G05-PRESENT an ablation lane is allowed: it names a non-default value, and this check refuses only a default that makes every lane one
    NOTE CHK-G05-PRESENT that the config took effect inside the guest is A8's marker and A14's evidence, not this check's
    PASS CHK-G05-PRESENT every non-ablation lane carries statsd-only LD_LIBRARY_PATH and ro.vndk.version=34, at /tmp/tmp.0BhbhFinqu/pass-workflow
    PROOF OK: exit 0 -
--- vndk-default-off
    vndk:        input default 'off', winning '34'
    inject:      input default 'copy', winning 'copy', libraries libstatspull.so, libstatssocket.so
    ld_library:  scripts/harness-vendor/zz-harness-serial.rc -> /apex/com.android.os.statsd/lib64 (statsd-only)
    NOTE CHK-G05-PRESENT an ablation lane is allowed: it names a non-default value, and this check refuses only a default that makes every lane one
    NOTE CHK-G05-PRESENT that the config took effect inside the guest is A8's marker and A14's evidence, not this check's
    FATAL CHK-G05-PRESENT G05-VNDK-DEFAULT .github/workflows/harness.yml defaults `vndk` to 'off'; A10's winning config is ro.vndk.version=34, so every lane that names nothing would run an ablation instead of the winning config
    CHK-G05-PRESENT: the G-05 winning config is not what a lane gets (G05-VNDK-DEFAULT)
    PROOF OK: exit 1 G05-VNDK-DEFAULT
--- vndk-unwired
    vndk:        input default '34', winning '34'
    inject:      input default 'copy', winning 'copy', libraries libstatspull.so, libstatssocket.so
    ld_library:  scripts/harness-vendor/zz-harness-serial.rc -> /apex/com.android.os.statsd/lib64 (statsd-only)
    NOTE CHK-G05-PRESENT an ablation lane is allowed: it names a non-default value, and this check refuses only a default that makes every lane one
    NOTE CHK-G05-PRESENT that the config took effect inside the guest is A8's marker and A14's evidence, not this check's
    FATAL CHK-G05-PRESENT G05-VNDK-WIRED .github/workflows/harness.yml does not pass the `vndk` input to the pass as VNDK_VERSION: the winning value would be declared and never reach the lane
    CHK-G05-PRESENT: the G-05 winning config is not what a lane gets (G05-VNDK-WIRED)
    PROOF OK: exit 1 G05-VNDK-WIRED
--- vndk-not-applied
    vndk:        input default '34', winning '34'
    inject:      input default 'copy', winning 'copy', libraries libstatspull.so, libstatssocket.so
    ld_library:  scripts/harness-vendor/zz-harness-serial.rc -> /apex/com.android.os.statsd/lib64 (statsd-only)
    NOTE CHK-G05-PRESENT an ablation lane is allowed: it names a non-default value, and this check refuses only a default that makes every lane one
    NOTE CHK-G05-PRESENT that the config took effect inside the guest is A8's marker and A14's evidence, not this check's
    FATAL CHK-G05-PRESENT G05-VNDK-APPLIED scripts/run-pass.sh does not rewrite ro.vndk.version from VNDK_VERSION: the pin is declared and not applied, which is the state G-05 was chosen to leave
    CHK-G05-PRESENT: the G-05 winning config is not what a lane gets (G05-VNDK-APPLIED)
    PROOF OK: exit 1 G05-VNDK-APPLIED
--- inject-default-off
    vndk:        input default '34', winning '34'
    inject:      input default 'off', winning 'copy', libraries libstatspull.so, libstatssocket.so
    ld_library:  scripts/harness-vendor/zz-harness-serial.rc -> /apex/com.android.os.statsd/lib64 (statsd-only)
    NOTE CHK-G05-PRESENT an ablation lane is allowed: it names a non-default value, and this check refuses only a default that makes every lane one
    NOTE CHK-G05-PRESENT that the config took effect inside the guest is A8's marker and A14's evidence, not this check's
    FATAL CHK-G05-PRESENT G05-INJECT-DEFAULT .github/workflows/harness.yml defaults `inject_mode` to 'off'; the winning config is 'copy' (the two statsd libraries in /system/lib64)
    CHK-G05-PRESENT: the G-05 winning config is not what a lane gets (G05-INJECT-DEFAULT)
    PROOF OK: exit 1 G05-INJECT-DEFAULT
--- inject-not-wired
    vndk:        input default '34', winning '34'
    inject:      input default 'copy', winning 'copy', libraries libstatspull.so, libstatssocket.so
    ld_library:  scripts/harness-vendor/zz-harness-serial.rc -> /apex/com.android.os.statsd/lib64 (statsd-only)
    NOTE CHK-G05-PRESENT an ablation lane is allowed: it names a non-default value, and this check refuses only a default that makes every lane one
    NOTE CHK-G05-PRESENT that the config took effect inside the guest is A8's marker and A14's evidence, not this check's
    FATAL CHK-G05-PRESENT G05-INJECT-WIRED .github/workflows/harness.yml does not pass the `inject_mode` input to the strip
    CHK-G05-PRESENT: the G-05 winning config is not what a lane gets (G05-INJECT-WIRED)
    PROOF OK: exit 1 G05-INJECT-WIRED
--- statsd-broad
    vndk:        input default '34', winning '34'
    inject:      input default 'copy', winning 'copy', libraries libstatspull.so, libstatssocket.so
    ld_library:  scripts/harness-vendor/zz-harness-serial.rc -> /apex/com.android.os.statsd/lib64 (statsd-only)
    NOTE CHK-G05-PRESENT an ablation lane is allowed: it names a non-default value, and this check refuses only a default that makes every lane one
    NOTE CHK-G05-PRESENT that the config took effect inside the guest is A8's marker and A14's evidence, not this check's
    FATAL CHK-G05-PRESENT G05-STATSD-ONLY scripts/strip.sh injects libstatspull.so, libstatssocket.so, libc.so; the winning config is statsd-only, exactly libstatspull.so, libstatssocket.so
    CHK-G05-PRESENT: the G-05 winning config is not what a lane gets (G05-STATSD-ONLY)
    PROOF OK: exit 1 G05-STATSD-ONLY
--- ldpath-broad
    vndk:        input default '34', winning '34'
    inject:      input default 'copy', winning 'copy', libraries libstatspull.so, libstatssocket.so
    ld_library:  scripts/harness-vendor/zz-harness-serial.rc -> /apex/com.android.os.statsd/lib64 (statsd-only)
    NOTE CHK-G05-PRESENT an ablation lane is allowed: it names a non-default value, and this check refuses only a default that makes every lane one
    NOTE CHK-G05-PRESENT that the config took effect inside the guest is A8's marker and A14's evidence, not this check's
    FATAL CHK-G05-PRESENT G05-LDPATH-NOT-STATSD-ONLY scripts/harness-vendor/zz-harness-serial.rc exports LD_LIBRARY_PATH=/apex/com.android.os.statsd/lib64:/apex/com.android.runtime/lib64; the winning config is statsd-only, exactly /apex/com.android.os.statsd/lib64. A broader path changes the linker namespace the vendor sees, which is the deviation G-05 was chosen over
    CHK-G05-PRESENT: the G-05 winning config is not what a lane gets (G05-LDPATH-NOT-STATSD-ONLY)
    PROOF OK: exit 1 G05-LDPATH-NOT-STATSD-ONLY
--- rc-unused
    vndk:        input default '34', winning '34'
    inject:      input default 'copy', winning 'copy', libraries libstatspull.so, libstatssocket.so
    ld_library:  scripts/harness-vendor/zz-harness-serial.rc -> /apex/com.android.os.statsd/lib64 (statsd-only)
    NOTE CHK-G05-PRESENT an ablation lane is allowed: it names a non-default value, and this check refuses only a default that makes every lane one
    NOTE CHK-G05-PRESENT that the config took effect inside the guest is A8's marker and A14's evidence, not this check's
    FATAL CHK-G05-PRESENT G05-RC-UNUSED scripts/lib.sh does not install scripts/harness-vendor/zz-harness-serial.rc into the vendor image: a config in a file the pass never copies is a config no lane runs
    CHK-G05-PRESENT: the G-05 winning config is not what a lane gets (G05-RC-UNUSED)
    PROOF OK: exit 1 G05-RC-UNUSED
--- missing-workflow
    FATAL CHK-G05-PRESENT G05-ARGS .github/workflows/harness.yml is not in the tree: A10's winning config cannot be decided from files that are not there
    PROOF OK: exit 2 G05-ARGS

10/10 cases behaved
```
