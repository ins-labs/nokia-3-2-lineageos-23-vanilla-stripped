# PROOF: CHK-HARNESS-PIN

A11 is "Harness pin = recorded baseline; pin bump is its own variable, never bundled with dispatch fix". The plan names no artefact, so the check reads the tree: `scripts/pins.env` is the record, and the workflow and script files that consume a pin are compared against it. Each case below is a small tree that breaks one thing, or leaves out the thing that would decide it. The passing case comes first, so the refusals are refusals and not a blanket no.

Run on 2026-12-22 with `bash checks/fixtures/proof_harness_pin.sh` on this tree; the output is the check's own, pasted whole.

```
--- pass-baseline
    baseline: scripts/pins.env, 7 recorded values, 4 pin families (GSI_ASSET, VM, FIRMWARE_DEB, TEST_APK)
    pins:     2 sha256, 2 urls, 1 versions
    consumer: .github/workflows/boot-test.yml: 0 sha256 literals, 0 download urls, 0 version literals, 0 of them its own copy
    consumer: .github/workflows/harness.yml: 0 sha256 literals, 1 download urls, 1 version literals, 2 of them its own copy
    consumer: scripts/run-pass.sh: 0 sha256 literals, 0 download urls, 0 version literals, 0 of them its own copy
    consumer: scripts/strip.sh: 0 sha256 literals, 0 download urls, 0 version literals, 0 of them its own copy
    NOTE CHK-HARNESS-PIN a literal that equals the record is reported, not refused: the drift A11 names is a pin that disagrees with the baseline, and a bump that leaves a copy behind is refused here
    NOTE CHK-HARNESS-PIN commit boundaries are not read: the history half of A11 is decided by making a partial bump fail, not by inspecting a diff
    PASS CHK-HARNESS-PIN every pin literal agrees with scripts/pins.env and no consumer reads a pin it cannot resolve, at /tmp/tmp.0frwU3f7dx/pass-baseline
    PROOF OK: exit 0 -
--- sha-drift
    baseline: scripts/pins.env, 7 recorded values, 4 pin families (GSI_ASSET, VM, FIRMWARE_DEB, TEST_APK)
    pins:     2 sha256, 2 urls, 1 versions
    consumer: .github/workflows/boot-test.yml: 0 sha256 literals, 0 download urls, 0 version literals, 0 of them its own copy
    consumer: .github/workflows/harness.yml: 1 sha256 literals, 1 download urls, 1 version literals, 2 of them its own copy
    consumer: scripts/run-pass.sh: 0 sha256 literals, 0 download urls, 0 version literals, 0 of them its own copy
    consumer: scripts/strip.sh: 0 sha256 literals, 0 download urls, 0 version literals, 0 of them its own copy
    NOTE CHK-HARNESS-PIN a literal that equals the record is reported, not refused: the drift A11 names is a pin that disagrees with the baseline, and a bump that leaves a copy behind is refused here
    NOTE CHK-HARNESS-PIN commit boundaries are not read: the history half of A11 is decided by making a partial bump fail, not by inspecting a diff
    FATAL CHK-HARNESS-PIN PIN-LITERAL-DRIFT .github/workflows/harness.yml:26 carries sha256 cccccccccccccccc... which is not a recorded pin; a pin that disagrees with the baseline is a lane running an input nobody recorded
    CHK-HARNESS-PIN: the harness pin is not the recorded baseline (PIN-LITERAL-DRIFT)
    PROOF OK: exit 1 PIN-LITERAL-DRIFT
--- url-drift
    baseline: scripts/pins.env, 7 recorded values, 4 pin families (GSI_ASSET, VM, FIRMWARE_DEB, TEST_APK)
    pins:     2 sha256, 2 urls, 1 versions
    consumer: .github/workflows/boot-test.yml: 0 sha256 literals, 0 download urls, 0 version literals, 0 of them its own copy
    consumer: .github/workflows/harness.yml: 0 sha256 literals, 1 download urls, 1 version literals, 1 of them its own copy
    consumer: scripts/run-pass.sh: 0 sha256 literals, 0 download urls, 0 version literals, 0 of them its own copy
    consumer: scripts/strip.sh: 0 sha256 literals, 0 download urls, 0 version literals, 0 of them its own copy
    NOTE CHK-HARNESS-PIN a literal that equals the record is reported, not refused: the drift A11 names is a pin that disagrees with the baseline, and a bump that leaves a copy behind is refused here
    NOTE CHK-HARNESS-PIN commit boundaries are not read: the history half of A11 is decided by making a partial bump fail, not by inspecting a diff
    FATAL CHK-HARNESS-PIN PIN-URL-DRIFT .github/workflows/harness.yml:22 downloads https://example.invalid/releases/other.img.xz, which is not a recorded pin
    CHK-HARNESS-PIN: the harness pin is not the recorded baseline (PIN-URL-DRIFT)
    PROOF OK: exit 1 PIN-URL-DRIFT
--- missing-triple
    baseline: scripts/pins.env, 6 recorded values, 4 pin families (GSI_ASSET, VM, FIRMWARE_DEB, TEST_APK)
    pins:     2 sha256, 2 urls, 1 versions
    consumer: .github/workflows/boot-test.yml: 0 sha256 literals, 0 download urls, 0 version literals, 0 of them its own copy
    consumer: .github/workflows/harness.yml: 0 sha256 literals, 1 download urls, 1 version literals, 2 of them its own copy
    consumer: scripts/run-pass.sh: 0 sha256 literals, 0 download urls, 0 version literals, 0 of them its own copy
    consumer: scripts/strip.sh: 0 sha256 literals, 0 download urls, 0 version literals, 0 of them its own copy
    NOTE CHK-HARNESS-PIN a literal that equals the record is reported, not refused: the drift A11 names is a pin that disagrees with the baseline, and a bump that leaves a copy behind is refused here
    NOTE CHK-HARNESS-PIN commit boundaries are not read: the history half of A11 is decided by making a partial bump fail, not by inspecting a diff
    FATAL CHK-HARNESS-PIN PIN-BASELINE-TRIPLE scripts/pins.env records GSI_ASSET_URL but no GSI_ASSET_SIZE: a pin without its size and hash is not a recorded baseline, because nothing can be checked against it
    CHK-HARNESS-PIN: the harness pin is not the recorded baseline (PIN-BASELINE-TRIPLE)
    PROOF OK: exit 1 PIN-BASELINE-TRIPLE
--- duplicate-key
    baseline: scripts/pins.env, 7 recorded values, 4 pin families (GSI_ASSET, VM, FIRMWARE_DEB, TEST_APK)
    pins:     2 sha256, 2 urls, 1 versions
    consumer: .github/workflows/boot-test.yml: 0 sha256 literals, 0 download urls, 0 version literals, 0 of them its own copy
    consumer: .github/workflows/harness.yml: 0 sha256 literals, 1 download urls, 1 version literals, 2 of them its own copy
    consumer: scripts/run-pass.sh: 0 sha256 literals, 0 download urls, 0 version literals, 0 of them its own copy
    consumer: scripts/strip.sh: 0 sha256 literals, 0 download urls, 0 version literals, 0 of them its own copy
    NOTE CHK-HARNESS-PIN a literal that equals the record is reported, not refused: the drift A11 names is a pin that disagrees with the baseline, and a bump that leaves a copy behind is refused here
    NOTE CHK-HARNESS-PIN commit boundaries are not read: the history half of A11 is decided by making a partial bump fail, not by inspecting a diff
    FATAL CHK-HARNESS-PIN PIN-BASELINE-DUPLICATE scripts/pins.env:4 assigns GSI_ASSET_SIZE again; two values for one pin is a record that cannot say which one a lane ran
    CHK-HARNESS-PIN: the harness pin is not the recorded baseline (PIN-BASELINE-DUPLICATE)
    PROOF OK: exit 1 PIN-BASELINE-DUPLICATE
--- version-drift
    baseline: scripts/pins.env, 7 recorded values, 4 pin families (GSI_ASSET, VM, FIRMWARE_DEB, TEST_APK)
    pins:     2 sha256, 2 urls, 1 versions
    consumer: .github/workflows/boot-test.yml: 0 sha256 literals, 0 download urls, 0 version literals, 0 of them its own copy
    consumer: .github/workflows/harness.yml: 0 sha256 literals, 1 download urls, 1 version literals, 0 of them its own copy
    consumer: scripts/run-pass.sh: 0 sha256 literals, 0 download urls, 0 version literals, 0 of them its own copy
    consumer: scripts/strip.sh: 0 sha256 literals, 0 download urls, 0 version literals, 0 of them its own copy
    NOTE CHK-HARNESS-PIN a literal that equals the record is reported, not refused: the drift A11 names is a pin that disagrees with the baseline, and a bump that leaves a copy behind is refused here
    NOTE CHK-HARNESS-PIN commit boundaries are not read: the history half of A11 is decided by making a partial bump fail, not by inspecting a diff
    FATAL CHK-HARNESS-PIN PIN-URL-DRIFT .github/workflows/harness.yml:22 downloads http://example.invalid/pool/fw_2024.02-3ubuntu9_all.deb, which is not a recorded pin
    FATAL CHK-HARNESS-PIN PIN-VERSION-DRIFT .github/workflows/harness.yml:7 names version 2024.02-3ubuntu9, and the record's version is 2024.02-2ubuntu0.10; a dispatch that names a version the record does not hold is a pin bump outside the baseline
    CHK-HARNESS-PIN: the harness pin is not the recorded baseline (PIN-URL-DRIFT, PIN-VERSION-DRIFT)
    PROOF OK: exit 1 PIN-VERSION-DRIFT
--- unpinned-input
    baseline: scripts/pins.env, 7 recorded values, 4 pin families (GSI_ASSET, VM, FIRMWARE_DEB, TEST_APK)
    pins:     2 sha256, 2 urls, 1 versions
    consumer: .github/workflows/boot-test.yml: 0 sha256 literals, 0 download urls, 0 version literals, 0 of them its own copy
    consumer: .github/workflows/harness.yml: 0 sha256 literals, 1 download urls, 0 version literals, 0 of them its own copy
    consumer: scripts/run-pass.sh: 0 sha256 literals, 0 download urls, 0 version literals, 0 of them its own copy
    consumer: scripts/strip.sh: 0 sha256 literals, 0 download urls, 0 version literals, 0 of them its own copy
    NOTE CHK-HARNESS-PIN a literal that equals the record is reported, not refused: the drift A11 names is a pin that disagrees with the baseline, and a bump that leaves a copy behind is refused here
    NOTE CHK-HARNESS-PIN commit boundaries are not read: the history half of A11 is decided by making a partial bump fail, not by inspecting a diff
    FATAL CHK-HARNESS-PIN PIN-INPUT-UNPINNED .github/workflows/harness.yml:22 builds http://example.invalid/pool/fw_${FIRMWARE_PIN}_all.deb from FIRMWARE_PIN, whose default is empty: a dispatch that names nothing would download an input the record does not hold, which is A11's baseline missing from the lane
    CHK-HARNESS-PIN: the harness pin is not the recorded baseline (PIN-INPUT-UNPINNED)
    PROOF OK: exit 1 PIN-INPUT-UNPINNED
--- not-sourced
    baseline: scripts/pins.env, 7 recorded values, 4 pin families (GSI_ASSET, VM, FIRMWARE_DEB, TEST_APK)
    pins:     2 sha256, 2 urls, 1 versions
    consumer: .github/workflows/boot-test.yml: 0 sha256 literals, 0 download urls, 0 version literals, 0 of them its own copy
    consumer: .github/workflows/harness.yml: 0 sha256 literals, 1 download urls, 1 version literals, 2 of them its own copy
    consumer: scripts/run-pass.sh: 0 sha256 literals, 0 download urls, 0 version literals, 0 of them its own copy
    consumer: scripts/strip.sh: 0 sha256 literals, 0 download urls, 0 version literals, 0 of them its own copy
    NOTE CHK-HARNESS-PIN a literal that equals the record is reported, not refused: the drift A11 names is a pin that disagrees with the baseline, and a bump that leaves a copy behind is refused here
    NOTE CHK-HARNESS-PIN commit boundaries are not read: the history half of A11 is decided by making a partial bump fail, not by inspecting a diff
    FATAL CHK-HARNESS-PIN PIN-NOT-SOURCED scripts/run-pass.sh reads $FIRMWARE_DEB_SIZE but defines it nowhere and does not `source ./pins.env`: at run time that variable is empty, and the pin the lane would run is no pin at all
    FATAL CHK-HARNESS-PIN PIN-NOT-SOURCED scripts/run-pass.sh reads $GSI_ASSET_SIZE but defines it nowhere and does not `source ./pins.env`: at run time that variable is empty, and the pin the lane would run is no pin at all
    CHK-HARNESS-PIN: the harness pin is not the recorded baseline (PIN-NOT-SOURCED)
    PROOF OK: exit 1 PIN-NOT-SOURCED
--- no-baseline
    FATAL CHK-HARNESS-PIN PIN-ARGS /tmp/tmp.0frwU3f7dx/no-baseline/scripts/pins.env is not in the tree: A11's recorded baseline is missing
    PROOF OK: exit 2 PIN-ARGS

9/9 cases behaved
```
