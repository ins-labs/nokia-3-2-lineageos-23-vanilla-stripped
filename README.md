# LineageOS 23.2 arm64 GSI, stripped, with the boot-and-test harness that published it

A stripped build of MisterZtr's LineageOS 23.2 GSI (vanilla, ext4, arm64, Android 16), plus
the reproducible harness that reproduces the strip and proves the result still boots and
still works before anything is published.

The image is built for a Nokia 3.2 running a 4.9 kernel: `/system` had 64 MiB free and no
room for Gapps plus Magisk. This build removes 20 components (644.8 MB, 1,746 filesystem
entries) and leaves 678.7 MiB free, without leaving a single Settings, launcher, wallpaper,
camera, contacts or power-menu entry pointing at something that no longer exists.

This repository is not LineageOS and not MisterZtr's project. The image is his release
`v2026.05.24-lineage23.2` as republished in
[`ins-labs/lineageos-23.2-gsi-libhwui-fix`](https://github.com/ins-labs/lineageos-23.2-gsi-libhwui-fix)
(one byte changed in `/system/lib64/libhwui.so`), with components removed and nothing else
touched. No license is granted here.

## Run a ROM test in one dispatch

The whole test is one workflow dispatch with no other flags:

```
gh workflow run harness.yml -f variant_label=mytest
```

That flashes the image, boots it, waits for `sys.boot_completed`, verifies it from the serial
console, opens Settings > About device inside the guest, captures the screen from the guest
itself, and uploads `screens/guest-settings.png` and the full serial log with the run. It exits
non-zero if `sys.boot_completed` does not arrive inside the image budget. The only parameters
that ever need changing are the image (pinned in the workflow) and the VNDK pin.

### The winning configuration, recorded

Two faults sat between this image and a boot, and both come from the same place: the image's
vendor declares a VNDK version it does not ship, so `linkerconfig` dies before it writes any
linker namespace, and every binary whose libraries live in an APEX then fails to link.

| What | Setting | Why |
| --- | --- | --- |
| VNDK pin | `vndk: 30` (default) | the image ships v28-v34; pointing the vendor at one it ships lets `linkerconfig` finish. 30 (the vendor's declared version) and 34 both boot. |
| LD_LIBRARY_PATH export | not needed | `ro.vndk.version=30` or `34` alone reaches `sys.boot_completed`; the export was only ever needed to get odsign past the gate while the config was still broken. |
| Screenshot | inside the guest | this image never starts `adbd`, so adb cannot take the picture. A vendor service waits for `boot_completed`, opens `android.settings.DEVICE_INFO_SETTINGS`, runs `screencap`, and writes the PNG out over the serial console as base64; the pass decodes it into `screens/guest-settings.png`. |
| Live console | `live_control: on` (optional tool) | exposes the guest's hvc1 root shell as a tokenised page behind a cloudflared quick tunnel, URL printed into the serial log at boot. A tool for us, not part of the test result. |

Measured on this image, under TCG: boot_completed at guest t=665 (vndk 34) and t=678 (vndk 30).

## What the harness does

`.github/workflows/harness.yml` runs on `ubuntu-latest`, free minutes, no self-hosted
runner, no Docker:

1. **Strip.** Downloads the source asset, checks its size and sha256, decompresses it,
   applies `strip/cmds5.txt` through `debugfs -w`, runs `e2fsck -fy` and `e2fsck -fD -y`,
   and then proves the result: `e2fsck -fn` clean, the exact geometry from the manifest,
   a path diff of exactly 1,746 entries removed and 0 added, and every surviving file
   byte-identical to the source by sha256.
2. **Boot, twice.** Two jobs in parallel, one per image: the untouched source (control) and
   the stripped build (candidate). Each boots jqssun's LineageOS 23.2 arm64 virtio VM under
   QEMU software emulation (no KVM), then flashes the image under test into the VM's
   `system` partition with `fastboot`, and boots it. The harness refuses to trust a result
   unless the running system's `ro.system.build.fingerprint` matches the `build.prop` inside
   the image, and a marker path proves which of the two images is actually running.
3. **Test.** Identical pass on both: boot to `sys.boot_completed`, identity, launcher and
   app drawer, wallpaper picker, notification shade, every top-level Settings page, camera,
   files, contacts, dialer, an APK install, audio playback, a screenshot, and a logcat scan
   for `FATAL EXCEPTION` and `ANR` over the whole pass.
4. **Publish.** Only when both passes are green. The release asset is the stripped
   `.img.xz`; the notes carry the strip evidence, every test with its result on both images,
   and the full component-by-component manifest.

The control run is the point. If the untouched image fails, the harness is wrong, not the
debloat, and nothing is published.

## Why a VM and not the phone

Nothing free hosts an arm64 Android image for a click-and-boot, and the phone is the thing
being prepared, not a test rig. The LineageOS virtio VM runs the same LineageOS branch
(23.2) as the image, so the image's system side meets a matching vendor side, and QEMU's
software emulation runs on an ordinary x86 runner. It is slower and shallower than the
device: it catches missing packages, dangling UI entries, framework crashes, installer and
audio breakage. It does not certify the radio, the camera hardware or Play certification,
and it says nothing about the Nokia's 4.9 kernel beyond what the source image already
carried.

## Running it yourself

```
gh workflow run harness.yml -f stage=full -f publish=false
```

`stage=strip` reproduces and verifies the image without booting anything. `stage=probe`
boots the VM once and reports whether it reaches `adb` and `fastbootd`, which is the cheap
way to check the environment after a QEMU or platform-tools change.

Locally, with `qemu-system-arm`, `qemu-efi-aarch64`, `qemu-utils`, `adb`, `fastboot`,
`e2fsprogs` and `xz` installed:

```
ROM_WORK=/path/with/15gb ./scripts/strip.sh
ROM_WORK=/path/with/15gb ./scripts/run-pass.sh control   "$ROM_WORK/base.img"     full
ROM_WORK=/path/with/15gb ./scripts/run-pass.sh candidate "$ROM_WORK/stripped.img" full
```

## Layout

| path | what it is |
|---|---|
| `strip/cmds5.txt` | the 1,772 `debugfs` commands, 1,710 `rm` then 62 `rmdir`, deepest first; absolute paths inside the image |
| `strip/emit5.py` | regenerates `cmds5.txt` from a `debugfs rdump` of the source image |
| `strip/MANIFEST.md` | totals, hashes, build steps, and all 37 components with what each did and why it went |
| `scripts/strip.sh` | reproduce and verify the strip |
| `scripts/run-pass.sh` | one full pass: VM, flash, boot, tests |
| `scripts/tests.py` | the test suite, adb only |
| `scripts/notes.py` | composes the release notes from the evidence |
| `scripts/pins.env` | every downloaded input, pinned by size and sha256 |

## The gate is the filesystem, not the raw image hash

An ext4 image is not a content-addressed artifact. `e2fsck` stamps the superblock with the
wall clock and `rm` rewrites directory and inode timestamps, so two runs of the identical
commands hash differently: two runs of this strip fifty seconds apart differed in 1,850
bytes and produced different sha256 values. The harness therefore gates on what does
reproduce, and records the raw hash in the notes as informational:

- decompressed source sha256 `fe7bb7f6…6fe7d1`
- 173,741 free blocks and 1,837 free inodes after stripping
- `e2fsck -fn` clean
- 1,746 paths removed, 0 added
- all 6,050 surviving files byte-identical to the source
- image size unchanged at 2,733,260,800 bytes

## Flashing the result

```
xz -d LineageOS-23.2-20260524-VANILLA-EXT4-GSI-libhwui-fix-stripped.img.xz
fastboot flash system LineageOS-23.2-20260524-VANILLA-EXT4-GSI-libhwui-fix-stripped.img
```

It is the same shape as the source image: plain raw ext4, same size, same geometry, so it
takes `fastboot flash system` exactly like the original. `strip/MANIFEST.md` lists what is
no longer inside it.

### Local QMP display/input

On a disposable harness VM, dispatch `harness.yml` with `qmp_input: on` (default
`off`). QEMU listens only on `<outdir>/qmp-private/control.sock`, under a
user-only directory. The pass records the socket path as `qmp-local-socket`.
No browser tunnel, host port, or remote QMP listener is created. The socket and
its frames are only accessible on the VM host while the lane is running.
Disable by leaving `qmp_input` off on the next run.

On the VM host, use `python3 scripts/qmp-display.py OUTDIR shot before.ppm`.
Inspect the returned image before choosing a target. Use `move X Y WIDTH HEIGHT`
or `tap X Y WIDTH HEIGHT` in place of `shot before.ppm`, taking coordinates and
dimensions from the latest frame. Then take another `shot` with a new name to
verify the change. `key QCODE` sends a single key press and release. A successful
QMP command only confirms delivery to QEMU, not a visible guest change.

For the smallest in-job proof, set `qmp_input: on` and `qmp_proof_tap: 52,32`.
This tests the known Back button of Settings > About device at 1280x800, not
first-run setup. It records whether the expected header is present and still
saves the frame sequence around the fixed-coordinate probe if the header differs.
A tap with no verified target is not recorded as Settings navigation. The
job stores each captured step as a timestamped PNG in `qmp-frames-*`, and lists
observed pixel changes in the job summary. Re-run with an adjusted coordinate
only after inspecting the frame; coordinates are constrained to the same button.

For a more visible response, use `qmp_proof_tap: 600,480` for the Legal
information row on the inspected 1280x800 About device layout. The index logs
QEMU's current pointer and both pixel and wire coordinates; 0..32767 is the
QMP protocol range, not a guest input-device measurement. `qmp_input:
virtio-tablet` substitutes one VirtIO absolute tablet for the USB tablet; the
keyboard, guest image, ADB and SELinux settings are unchanged.

`guest_logcat_loki: on` opts a disposable image lane into continuous all-buffer
logcat over the second local virtio console to the configured Grafana Cloud Loki
push endpoint. It uses the repo's Loki write credential; do not enable it until
a synthetic push is accepted. Find it under `{job="rom-harness", source="guest-logcat",
run_id="<run id>", variant="control", stage="image"}`. The raw console spool is
local and is not in the Actions artifact. The artifact reports captured/sent
counts plus Android event-based ANRs and crashes, process starts after prior
starts, and E/F lines. Unmapped PIDs remain unknown; these are observation counts,
not unique faults. No developer-options or USB-debugging settings are changed.

The guest-logcat writer uses the existing `rom-harness-logs` write policy via
repository secret `ROM_GUEST_LOKI_TOKEN`. Use the Loki stack's numeric tenant
ID, not the Grafana login or the policy name. Other publishing jobs' secrets
are unchanged.

### One-off TCG performance profile

Dispatch the exact label `perf-timeout4-display1024` on a control lane with
fresh/erased userdata and `qmp_proof_tap: off`. The harness verifies the normal
source first, then flashes a disposable copy with `ro.hw_timeout_multiplier=4`
in the system build property file. The vendor probe waits for WindowManager,
then requests 1024x600 logical size and 160 density and logs the effective
values and whether the guest had already reported boot_completed. The unchanged
label leaves both experiments off. No input target from the normal 1280x800
proof should be reused at this logical size. A decrease in watchdog kills is
not by itself evidence of better stability, since the timeout setting changes
when Android decides to kill a blocked process.
