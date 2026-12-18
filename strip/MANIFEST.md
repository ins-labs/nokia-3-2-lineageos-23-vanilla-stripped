# Strip manifest - LineageOS 23.2 arm64 A-only VANILLA EXT4 GSI

## Totals

| | |
|---|---|
| Components removed | 37 items, 1,848 filesystem entries |
| Space freed | 663.3 MB of allocated file data |
| Free on `/system` before | 16,417 blocks = 67,244,032 B = 64.1 MiB (6.4% of the filesystem) |
| Free on `/system` after | 178,218 blocks = 729,980,928 B = 696.2 MiB |
| Free inodes before | 91 of 8,736 |
| Free inodes after | 1,939 of 8,736 |
| Filesystem | ext4, 656,750 blocks x 4,096 B = 2,690,048,000 B, 8,736 inodes |
| Raw image size (before and after) | 2,733,260,800 B |

## Images and hashes

Source asset (what `cmds3.txt` applies to):

- URL: https://github.com/ins-labs/lineageos-23.2-gsi-libhwui-fix/releases/download/v2026.05.24-lineage23.2-libhwui1/LineageOS-23.2-20260524-VANILLA-EXT4-GSI-libhwui-fix.img.xz
- Compressed size: 962,242,344 B
- Decompress with `xz -dc`, which yields a raw ext4 of 2,733,260,800 B
- Raw ext4 sha256: `fe7bb7f633528ef93aaad7a7b23278960600422946910770593b00a1006fe7d1`

Result measured for this manifest:

- `work3.img`, 2,733,260,800 B, sha256 `efb8a0bd3462cce981b995b8416ab73b6e2d50370085f231e7a5fd627a3da858`
- Filesystem state clean, `e2fsck -fn` reports no errors
- Path diff against an extraction of the source: 1,848 entries removed, 0 added

`cmds3.txt` was generated against that exact raw ext4. Every path in it is absolute inside the image (`/system/...`) and 1,908 lines long: 1,761 `rm` commands first, deepest first, then 147 `rmdir`, also deepest first. Nothing in it depends on the host filesystem, on permissions, or on a rooted mount.

## Build steps

```sh
xz -dc LineageOS-23.2-20260524-VANILLA-EXT4-GSI-libhwui-fix.img.xz > base.img
debugfs -w -f cmds3.txt base.img
e2fsck -fy base.img
e2fsck -fD -y base.img
e2fsck -fn base.img      # must report no errors before flashing
```

The result must pass `e2fsck` and keep the geometry above; the image stays a plain raw ext4 of unchanged size, so `fastboot flash system` takes it exactly like the original. Expect 178,218 free blocks and 1,939 free inodes after the two `e2fsck` passes; a different count means the input image or the command file was not the one described here.

## What is removed, in order of size

| # | Component | Size | What it did | Why removed |
|---|---|---|---|---|
| 1 | `com.android.vndk.v29.apex` | 103.8 MB | Vendor-NDK libraries for an Android 10 vendor image; apexd mounts only the one matching `ro.vndk.version`. | The phone reports `ro.vndk.version=30`, so nothing on it links against this apex. |
| 2 | `com.android.virt.apex` | 99.3 MB | The Android Virtualization Framework: pKVM guest support, the VM service and its libraries. | No VM can start on a Snapdragon 429; nothing on the device invokes it. |
| 3 | `com.android.vndk.v28.apex` | 94.5 MB | Vendor-NDK libraries for an Android 9 vendor image. | Unused at `ro.vndk.version=30`. |
| 4 | CJK and dead-script fonts (6 files) | 60.5 MB | `NotoSansCJK-Regular.ttc` and `NotoSerifCJK-Regular.ttc` (57.6 MB together) plus hentaigana, cuneiform, Egyptian hieroglyphs and Grantha fonts. | No CJK or ancient-script text on this device; Arabic, Latin and emoji fonts are kept. |
| 5 | `com.android.vndk.v33.apex` | 47.6 MB | Vendor-NDK libraries for an Android 13 vendor image. | Unused at `ro.vndk.version=30`. |
| 6 | `com.android.vndk.v34.apex` | 42.3 MB | Vendor-NDK libraries for an Android 14 vendor image. | Unused at `ro.vndk.version=30`. |
| 7 | `com.android.vndk.v32.apex` | 42.0 MB | Vendor-NDK libraries for an Android 12L vendor image. | Unused at `ro.vndk.version=30`. |
| 8 | `com.android.vndk.v31.apex` | 41.9 MB | Vendor-NDK libraries for an Android 12 vendor image. | Unused at `ro.vndk.version=30`. |
| 9 | Extra ringtones and alarms (169 files) | 35.6 MB | Sample sounds under `product/media/audio`; all 92 notification tones and every UI sound are kept. | Four ringtones (Orion, CyanTone, Argon, Oxygen) and four alarms (Hassium, CyanAlarm, Alarm_Beep_01, Timer) remain, including the three system defaults. |
| 10 | Vim runtime (1,060 files) | 25.2 MB | `system_ext/bin/vim`, its syntax and documentation tree under `system_ext/usr/share/vim`, and `system_ext/etc/vimrc`; usable only from an adb or root shell. | Termux supplies its own editor and nothing on the device launches vim. |
| 11 | `LineageSetupWizard` | 12.8 MB | The first-boot setup wizard. | The device boots straight to the launcher and no component references the wizard. |
| 12 | Treble overlays for other phones (450 files) | 8.4 MB | Per-device runtime resource overlays applied only when the device codename matches. | They belong to 450 other devices; `treble-overlay-nokia-nokia_3_2.apk` is kept. |
| 13 | `Twelve` | 8.0 MB | Lineage's music player app. | Replaced by the media apps Gapps installs; its launcher icon is the only surface. |
| 14 | `Etar` | 7.8 MB | Lineage's calendar app. | Replaced by Google Calendar; `CalendarProvider`, the shared storage backend, is kept. |
| 15 | `Glimpse` | 6.0 MB | Lineage's second gallery app. | Replaced by Google Photos; `Gallery2` is kept. |
| 16 | `ManagedProvisioning` | 5.3 MB | Sets up a work profile or a managed device when an admin app requests it. | No work profile in use, and `Settings.apk` contains no provisioning entry (`PROVISION_MANAGED_PROFILE`: zero hits). |
| 17 | `ExactCalculator` | 5.0 MB | The AOSP calculator app. | Replaced by the calculator in Gapps; only its launcher icon is affected. |
| 18 | `Stk` | 4.0 MB | SIM Toolkit; its launcher icon appears only while a SIM is inserted. | The phone has no SIM. |
| 19 | `Jelly` | 3.4 MB | The AOSP browser. | Chrome takes the browser role. |
| 20 | `Recorder` | 2.7 MB | The AOSP sound recorder app. | Replaced by Gapps; only its launcher icon is affected. |
| 21 | `Camelot` | 2.6 MB | Lineage's newer browser shell. | Chrome takes the browser role. |
| 22 | `MediaProviderLegacy` | 1.1 MB | The legacy MediaProvider package kept for upgrade paths. | The real MediaProvider comes from its own APEX, which is kept, so gallery and file access are unaffected. |
| 23 | `Tag` | 0.8 MB | The NFC tag reader and writer app. | The phone has no NFC hardware, so nothing launches it. |
| 24 | `PhotoTable` | 0.6 MB | The photo-table screen saver (a Daydream service). | Removing it only drops that option from Settings > Screen saver; the entry itself still opens. |
| 25 | `BackupRestoreConfirmation` | 0.5 MB | The confirmation dialog the framework shows when a backup transport asks for one. | It has no menu entry of its own; backup UI is provided by Seedvault, which is kept. |
| 26 | `SimAppDialog` | 0.5 MB | Carries SIM application prompts to the user. | The phone has no SIM. |
| 27 | `CarrierDefaultApp` | 0.2 MB | Answers carrier default-app intents on carrier builds. | No UI, and no carrier configuration uses it here. |
| 28 | `SecureElement` | 0.2 MB | The embedded secure-element service. | The phone has no eSE, so no code path reaches it. |
| 29 | `WallpaperBackup` | 0.1 MB | Backs up and restores the wallpaper across devices. | No UI of its own and no menu entry points at it. |
| 30 | `LocalContactsBackup` | 0.1 MB | Lineage's on-device contacts backup helper. | Nothing references it, so no menu entry points at it. |
| 31 | `CameraExtensionsProxy` | 0.1 MB | A stub that advertises camera extension capabilities to apps. | Without it a camera app simply sees no extensions; no entry fails. |
| 32 | `QcRilAm` | 0.1 MB | Qualcomm's RIL audio-manager helper app. | No UI, and this phone's radio stack is MediaTek. |
| 33 | `BluetoothMidiService` | 0.1 MB | Exposes MIDI instruments over Bluetooth LE. | No UI and no MIDI use on this device. |
| 34 | `PartnerBookmarksProvider` | 0.1 MB | Serves a carrier's preloaded bookmarks to the browser. | No UI, and no carrier bookmarks are configured. |
| 35 | `PacProcessor` | 0.1 MB | Evaluates proxy auto-config scripts for the network stack. | No UI, and no PAC proxy is configured. |
| 36 | `BookmarkProvider` | 0.1 MB | The AOSP browser's bookmark store. | Chrome keeps its own bookmark store. |
| 37 | `WAPPushManager` | 0.1 MB | Handles WAP push messages from the carrier. | No SIM and no UI. |

**Total: 663.3 MB removed, 1,848 entries, leaving 696.2 MiB free and 1,939 free inodes on `/system`.**

## Deliberately kept, and why

- `com.android.vndk.v30.apex` (114.8 MB) - the apex matching the phone's `ro.vndk.version=30`; removing it would leave the vendor unable to load its NDK libraries.
- `DeviceDiagnostics` (15.7 MB) - `Settings.apk` carries its package name and a System > Device diagnostics entry could not be ruled out.
- Every component whose removal would leave a Settings, launcher, wallpaper-picker, camera, contacts or power-menu entry pointing at nothing: ThemePicker, Seedvault, EmergencyInfo, AvatarPicker, LiveWallpapersPicker, BuiltInPrintService, PrintSpooler, PrintRecommendationService, QuickAccessWallet, AudioFX, PrivateSpace, EasterEgg, AccessibilityMenu, DeviceAsWebcam, Profiles.
- `webview.apk` (253 MB) - its 32-bit libraries are inside the signed APK; editing it would break the signature.
- `SystemUI`, `Settings`, `Launcher3QuickStep`, `framework.jar`, `services.jar`, the boot image under `framework/arm64` and `framework/arm`, all of `lib`/`lib64`, the art, runtime, i18n, conscrypt, media, wifi, bt, permission, tethering, adbd and telephonycore APEXes, `CredentialManager`, `Dialer`, `Contacts`, `Aperture`, `Gallery2`, `DocumentsUI`, `PackageInstaller`, `KeyChain`, `Shell`, `MtpService`, `TeleService`, `Telecom`, `NetworkStack` and all SELinux and permission configuration.

## Reproduction note

`emit3.py` regenerates `cmds3.txt` from a debugfs `rdump` extraction of the source image into `/downloads/root`; it recomputes every size from the extracted tree and refuses to emit if a listed path is missing. `cmds3.txt` is the authoritative artifact - the strip needs nothing but that file and the raw ext4 above.
