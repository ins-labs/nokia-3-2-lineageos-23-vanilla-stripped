# Clone slot: run Moos's lane as a copy, not a translation

Order from Sherbo (2026-12-20 17:37, via main): clone Moos's exact run. So this slot takes an
imported bundle and runs it verbatim. `.github/workflows/clone.yml` is the only machinery, and
everything it does is printed into the job log: fetch, hash check, unpack, `cat -n steps.sh`,
run, upload.

## What the bundle must contain

One `clone-bundle.tar.gz`, with a top-level `MANIFEST.sha256` and:

| path | required | what it is |
| --- | --- | --- |
| `MANIFEST.sha256` | yes | `sha256sum` output for every file in the bundle; checked before anything runs |
| `steps.sh` | yes | his command sequence, byte for byte, from the first command after the runner is up to the last thing he does |
| `workflow.yml` | no | his own workflow file. If it arrives, the better path is to commit it unmodified and dispatch it, so even the step wiring is his |
| `disk/` | no | his VM disk, or a recipe (URL + sha256 + the commands that build it) if the disk is too big to ship |
| `out/` | no | created by the job; where `steps.sh` leaves evidence |

The job refuses to run without `MANIFEST.sha256`, and refuses any file whose hash does not
match. A bundle that does not unpack clean is not a clone.

## What is ours in a clone run, and nothing else

1. The runner image and its preinstalled packages (whatever his lane needs, named in
   `runner_label`).
2. The fetch, hash check, unpack, `cat -n steps.sh`, `timeout` ceiling, and artifact upload.
3. No disk prep, no `INSECURE_ADB`, no super grow, no `pins.env`, no Loki shipper, no Slack
   poster, no capture rc, no marker services. If his lane needs any of those, they come from
   inside his bundle or the clone is not a clone.

## What I need from his side

Answered by measurement where I can, asked where I cannot:

1. **Runner label and OS.** His lane runs on what: `ubuntu-24.04`, `ubuntu-22.04`, self-hosted,
   arm64? QEMU, the UEFI firmware path and the kernel all differ, and our disk prep is written
   for the hosted x86 runner with `qemu-system-aarch64` and AAVMF.
2. **Disk size and format.** Our VM disk is a 5.00 GiB raw image (5,368,709,120 B) with an
   `super` of 4.00 GiB. If his is bigger, or a qcow2 he never converts, that is a different
   lane.
3. **Whether his `super` is pre-sized for the GSI.** This is the wall we just hit: our `system`
   is 1,080,586,240 B and the image needs 2,733,260,800 B, with only 558,592,000 B free in
   `super`, so fastbootd answers `Resizing 'system' FAILED (remote: 'Not enough space to
   resize partition')`. One line from him settles it: `fastboot getvar partition-size:system`
   in his fastbootd, or the output of `lpdump` on his disk.
4. **His exact command sequence between base boot and the flash.** Specifically: does he run
   `adb root`, `adb remount`, or neither; how `/vendor/build.prop` gets its
   `ro.vndk.version=34` (in place with `sed`, a pushed file, or a repacked vendor); where the
   vendor rc and the capture script are pushed; whether he ever sees `/vendor` empty.
5. **His flash command.** `fastboot flash system <img>` as-is, or with `--force`, `-S`, a
   sparse split, or a `resize-logical-partition` first.
6. **His QEMU line.** Machine type, cpu, memory, smp, the two drives, the UEFI code and vars,
   and how the console is attached (`-serial tcp:...`, `-chardev socket`, `ttyAMA0`), since
   that is how his console evidence is collected.
7. **His boot budgets** for the base VM and the image boot, and what he treats as
   `boot_completed`.
8. **The image he flashes.** Same GSI asset and hash as ours, or a different one.
9. **How his evidence comes out.** Serial log file, PNG path, artifact name, so the clone's
   upload carries the same thing and the comparison is like for like.
