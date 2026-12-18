# LineageOS 23.2 arm64 GSI, stripped, with the boot-and-test harness that published it

A stripped build of MisterZtr's LineageOS 23.2 GSI (vanilla, ext4, arm64, Android 16), plus
the reproducible harness that reproduces the strip and proves the result still boots and
still works before anything is published.

The image is built for a Nokia 3.2 running a 4.9 kernel: `/system` had 64 MiB free and no
room for Gapps plus Magisk. This build removes 21 components (644.9 MB, 1,752 filesystem
entries) and leaves 678.7 MiB free, without leaving a single Settings, launcher, wallpaper,
camera, contacts or power-menu entry pointing at something that no longer exists.

This repository is not LineageOS and not MisterZtr's project. The image is his release
`v2026.05.24-lineage23.2` as republished in
[`ins-labs/lineageos-23.2-gsi-libhwui-fix`](https://github.com/ins-labs/lineageos-23.2-gsi-libhwui-fix)
(one byte changed in `/system/lib64/libhwui.so`), with components removed and nothing else
touched. No license is granted here.

## What the harness does

`.github/workflows/harness.yml` runs on `ubuntu-latest`, free minutes, no self-hosted
runner, no Docker:

1. **Strip.** Downloads the source asset, checks its size and sha256, decompresses it,
   applies `strip/cmds4.txt` through `debugfs -w`, runs `e2fsck -fy` and `e2fsck -fD -y`,
   and then proves the result: `e2fsck -fn` clean, the exact geometry from the manifest,
   a path diff of exactly 1,752 entries removed and 0 added, and every surviving file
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
| `strip/cmds4.txt` | the 1,780 `debugfs` commands, 1,713 `rm` then 67 `rmdir`, deepest first; absolute paths inside the image |
| `strip/emit4.py` | regenerates `cmds4.txt` from a `debugfs rdump` of the source image |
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
- 173,753 free blocks and 1,843 free inodes after stripping
- `e2fsck -fn` clean
- 1,752 paths removed, 0 added
- all 6,047 surviving files byte-identical to the source
- image size unchanged at 2,733,260,800 bytes

## Flashing the result

```
xz -d LineageOS-23.2-20260524-VANILLA-EXT4-GSI-libhwui-fix-stripped.img.xz
fastboot flash system LineageOS-23.2-20260524-VANILLA-EXT4-GSI-libhwui-fix-stripped.img
```

It is the same shape as the source image: plain raw ext4, same size, same geometry, so it
takes `fastboot flash system` exactly like the original. `strip/MANIFEST.md` lists what is
no longer inside it.
