# Strip manifest - LineageOS 23.2 arm64 A-only VANILLA EXT4 GSI

Revision 5, applied as `strip/cmds5.txt` (keeps restored after review: ManagedProvisioning, the SIM stack including WAPPushManager, both AOSP browsers, camera extensions, Bluetooth MIDI, PAC processor, both bookmark providers, and the backup agents).

## Totals

| | |
|---|---|
| Components removed | 20 items, 1,746 filesystem entries |
| Space freed | 644.8 MB of allocated file data |
| Free on `/system` before | 16,417 blocks = 67,244,032 B = 64.1 MiB |
| Free on `/system` after | 173,741 blocks = 711,643,136 B = 678.7 MiB |
| Free inodes before | 91 of 8,736 |
| Free inodes after | 1,837 of 8,736 |
| Filesystem | ext4, 656,750 blocks x 4,096 B = 2,690,048,000 B, 8,736 inodes |
| Raw image size (before and after) | 2,733,260,800 B |

## Images and hashes

Source asset (what `cmds5.txt` applies to):

- URL: https://github.com/ins-labs/lineageos-23.2-gsi-libhwui-fix/releases/download/v2026.05.24-lineage23.2-libhwui1/LineageOS-23.2-20260524-VANILLA-EXT4-GSI-libhwui-fix.img.xz
- Compressed size: 962,242,344 B; `xz -dc` yields a raw ext4 of 2,733,260,800 B
- Raw ext4 sha256: `fe7bb7f633528ef93aaad7a7b23278960600422946910770593b00a1006fe7d1`

Result measured for this manifest:

- `work5.img`, 2,733,260,800 B, sha256 `fcb0b0f04ec3f8e7f7d64c311e99b25ffc1475491237af42b6ddad5cd99b2b90`
- Filesystem state clean, `e2fsck -fn` reports no errors
- Path diff against an extraction of the source: 1,746 entries removed, 0 added
- Every surviving regular file compared byte for byte against the source extraction: 0 differences

`cmds5.txt` has 1,772 lines: 1,710 `rm` then 62 `rmdir`, deepest first, all absolute inside the image (`/system/...`). It depends on nothing on the host: no root, no mount, no permissions.

## Build steps

```sh
xz -dc LineageOS-23.2-20260524-VANILLA-EXT4-GSI-libhwui-fix.img.xz > base.img
debugfs -w -f cmds5.txt base.img
e2fsck -fy base.img
e2fsck -fD -y base.img
e2fsck -fn base.img      # must report no errors before flashing
```

Expect 173,741 free blocks and 1,837 free inodes afterwards. A different count means the input image or the command file was not the one described here. The result stays a plain raw ext4 of unchanged size, so `fastboot flash system` takes it exactly like the original.

## What is removed, in order of size

| # | Component | Size | What it did | Why removed |
|---|---|---|---|---|
| 1 | `com.android.vndk.v29.apex` | 103.8 MB | Vendor-NDK libraries for an Android 10 vendor image; apexd mounts only the one matching `ro.vndk.version`. | The phone reports `ro.vndk.version=30`. |
| 2 | `com.android.virt.apex` | 99.3 MB | The Android Virtualization Framework: pKVM guest support, the VM service and its libraries. | No VM can start on a Snapdragon 429. |
| 3 | `com.android.vndk.v28.apex` | 94.5 MB | Vendor-NDK libraries for an Android 9 vendor image. | Unused at `ro.vndk.version=30`. |
| 4 | CJK and dead-script fonts (6 files) | 60.5 MB | The two CJK collections (57.6 MB) plus hentaigana, cuneiform, Egyptian hieroglyphs and Grantha. | No CJK or ancient-script text on this device; Arabic, Latin and emoji fonts are kept. |
| 5 | `com.android.vndk.v33.apex` | 47.6 MB | Vendor-NDK libraries for an Android 13 vendor image. | Unused at `ro.vndk.version=30`. |
| 6 | `com.android.vndk.v34.apex` | 42.3 MB | Vendor-NDK libraries for an Android 14 vendor image. | Unused at `ro.vndk.version=30`. |
| 7 | `com.android.vndk.v32.apex` | 42.0 MB | Vendor-NDK libraries for an Android 12L vendor image. | Unused at `ro.vndk.version=30`. |
| 8 | `com.android.vndk.v31.apex` | 41.9 MB | Vendor-NDK libraries for an Android 12 vendor image. | Unused at `ro.vndk.version=30`. |
| 9 | Extra ringtones and alarms (169 files) | 35.6 MB | Sample sounds; all 92 notification tones and every UI sound are kept. | Four ringtones (Orion, CyanTone, Argon, Oxygen) and four alarms (Hassium, CyanAlarm, Alarm_Beep_01, Timer) remain, including the three system defaults. |
| 10 | Vim runtime (1,060 files) | 25.2 MB | `system_ext/bin/vim`, its syntax and documentation tree, and `system_ext/etc/vimrc`; reachable only by typing `vim` in an adb or root shell. | Nothing in the image calls it: no init service, no script, no `EDITOR`/`VISUAL` setting, no APK reference, and no terminal app ships. `nano`, `bash`, `htop` and `rsync` stay in the same directory. |
| 11 | `LineageSetupWizard` | 12.8 MB | The first-boot setup wizard. | The device boots straight to the launcher; nothing references the wizard. |
| 12 | Treble overlays for other phones (450 files) | 8.4 MB | Per-device runtime resource overlays applied only when the device codename matches. | They belong to 450 other devices; `treble-overlay-nokia-nokia_3_2.apk` is kept. |
| 13 | `Twelve` | 8.0 MB | Lineage's music player app. | Replaced by the media app Gapps installs; only its launcher icon is affected. |
| 14 | `Etar` | 7.8 MB | Lineage's calendar app. | Replaced by Google Calendar; `CalendarProvider` is kept. |
| 15 | `Glimpse` | 6.0 MB | Lineage's second gallery app. | Replaced by Google Photos; `Gallery2` is kept. |
| 16 | `ExactCalculator` | 5.0 MB | The AOSP calculator app. | Replaced by the calculator in Gapps; only its launcher icon is affected. |
| 17 | `Recorder` | 2.7 MB | The AOSP sound recorder app. | Replaced by Gapps; only its launcher icon is affected. |
| 18 | `Tag` | 0.8 MB | The NFC tag reader and writer app. | The phone has no NFC hardware. |
| 19 | `PhotoTable` | 0.6 MB | The photo-table screen saver (a Daydream service). | Removing it only drops that option from Settings > Screen saver; the entry itself still opens. |
| 20 | `SecureElement` | 0.2 MB | The embedded secure-element service. | The phone has no eSE, so no code path reaches it. |

**Total: 644.8 MB removed, 1,746 entries, leaving 678.7 MiB free and 1,837 free inodes on `/system`.**

## Restored after review, and why

- `ManagedProvisioning` (5.3 MB) - sets up managed devices and work profiles; needed for unattended remote-management flows.
- SIM stack: `Stk` (4.0 MB), `SimAppDialog` (0.5 MB), `CarrierDefaultApp` (0.2 MB), `QcRilAm` (0.1 MB), `WAPPushManager` (0.1 MB) - the phone may still be used for GSM calls; `QcRilAm` is the Qualcomm RIL audio helper and the Nokia 3.2's modem is Qualcomm, and `WAPPushManager` is the carrier-side WAP push service that MMS notifications arrive through.
- Browsers: `Jelly` (3.4 MB) and `Camelot` (2.6 MB) - a working browser must exist even if no Gapps are installed. `webview.apk` was never in the cut.
- `CameraExtensionsProxy` (0.1 MB) - advertises camera extension capabilities to camera apps.
- `BluetoothMidiService` (0.1 MB) - MIDI over Bluetooth LE.
- `PacProcessor` (0.1 MB) - evaluates proxy auto-config scripts for the network stack.
- `BookmarkProvider` (0.1 MB) and `PartnerBookmarksProvider` (0.1 MB) - the bookmark store and partner-bookmark source the AOSP browsers read.
- `WallpaperBackup` (0.1 MB) - the backup agent that saves and restores the wallpaper; without it a backup round trip loses it.
- `LocalContactsBackup` (0.1 MB) - the contacts backup agent Seedvault uses; without it backups exclude contacts.
- `BackupRestoreConfirmation` (0.5 MB) - the framework's confirmation dialog for backup transports.
- `MediaProviderLegacy` (1.1 MB) - kept for the case where the image is flashed over existing pre-Android-14 data.

## Kept throughout

`com.android.vndk.v30.apex`, `webview.apk`, `SystemUI`, `Settings`, `Launcher3QuickStep`, `ThemePicker`, `Seedvault`, `EmergencyInfo`, `AvatarPicker`, `LiveWallpapersPicker`, the print stack, `QuickAccessWallet`, `AudioFX`, `PrivateSpace`, `EasterEgg`, `AccessibilityMenu`, `DeviceAsWebcam`, `Profiles`, `DeviceDiagnostics`, `CredentialManager`, `Dialer`, `Contacts`, `Aperture`, `Gallery2`, `DocumentsUI`, `PackageInstaller`, `KeyChain`, `Shell`, `MtpService`, `TeleService`, `Telecom`, `NetworkStack`, `framework.jar`, `services.jar`, the boot images under `framework/arm64` and `framework/arm`, all of `lib`/`lib64`, every runtime APEX, and all SELinux and permission configuration.

## Reproduction note

`emit5.py` regenerates `cmds5.txt` from a debugfs `rdump` extraction of the source image into `/downloads/root`; it recomputes every size from the extracted tree and refuses to emit if a listed path is missing. `cmds5.txt` is the authoritative artifact.
