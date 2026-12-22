# PROOF: CHK-RUNNER-LABEL

> **Current state (2026-12-22, after Moos's ruling).** Moos ruled "A12: arm64 runner only, no x86
> host. Move control lane" (Slack 1797920655.005409), so `--allow-x86-host` was removed from the
> check rather than left available. The transcript further down was recorded **before** that
> ruling and still shows the `--allow-x86-host` case; it is kept as the record of what the flag
> did, not as a description of the current check. The current run is appended at the end:
> 13 of 13 cases, the x86-runner case now refusing with no way to override it.

# CHK-RUNNER-LABEL, made to refuse

Run on 2026-12-22 with `bash checks/fixtures/proof_runner_label.sh` on this tree. Every case is a
real lane directory under `checks/fixtures/runner-label/` holding the lane's runner facts and
guest facts; the output is the check's own, pasted whole.

A12 is "x86 forbidden, arm64 only, TCG no KVM". The plan names no artefact, so the check defines
two - `runner-facts.txt` (`uname_m`, `runner_label`, `qemu_accel`, written on the runner before
QEMU starts) and `guest-facts.txt` (`abi`, `accel`, written in the guest after boot) - and says so
in its own docstring. What the cases establish:

- **x86, on both sides, named separately.** An x86 runner is `RUNNER-X86`; an x86 guest is
  `GUEST-NOT-ARM64`. They are different mistakes and a lane that fixes one should not have to
  guess which it hit.
- **arm64 only, not just "not x86".** A riscv64 runner is `RUNNER-NOT-ARM64`.
- **TCG, no KVM, on both sides.** `qemu_accel=kvm` on the runner is `RUNNER-KVM`; `accel=kvm` in
  the guest is `GUEST-KVM`; and two declarations about one lane that disagree are
  `ACCEL-CONFLICT`.
- **Absence is a refusal.** No runner facts, no guest facts, or a facts file missing the key that
  decides a claim (`FACT-MISSING`) - none of them passes, and none of them is filled in from the
  label, the workflow file or the other file.
- **Junk is a refusal.** A facts file that is not `<key>=<value>` is `RUNNER-FACTS-UNPARSEABLE`,
  and an accel the check cannot place is `RUNNER-ACCEL-UNKNOWN`.
- **The label decides nothing.** `runner_label` is printed on every run and never used: a label is
  a string the job was told, and `ubuntu-24.04` says nothing about the architecture.
- **The other reading of A12 was a switch and is now gone.** Moos ruled arm64 on both sides on
  2026-12-22, so the flag was removed rather than left available. Before that ruling, with
  `--allow-x86-host` an x86
  runner hosting an arm64 guest under TCG is admitted, and the run prints that it read A12 as a
  guest-architecture rule. The default refuses.

What it cannot prove, stated in the docstring: `qemu_accel` is a declaration about a command line,
and a guest can be wrong about its own accel - a KVM guest that boots on another clock source does
not print `kvm-clock`. A guest claiming `kvm` where the plan forbids it is caught, which is the
direction that matters; a guest claiming `tcg` on KVM hardware is not.

## One thing this check finds about the lane as it stands

`boot-test.yml` runs on `ubuntu-24.04`, and its own header comment says "Lane: ubuntu-24.04
(x86_64, QEMU TCG)". Under the default reading of A12 - the one that refuses more, and the one the
check was built to - the control lane's runner is x86 and `CHK-RUNNER-LABEL` refuses it, with the
arm64 guest it emulates making no difference. That is not a defect in the check: it is A12 applied
to the lane. The flag that made that reading explicit has been removed on Moos's ruling; this
  paragraph is kept as the record of what it did, not as a description of the current check, for whoever
owns the reading rather than a default that quietly permits it.

```
--- pass-control
    A12: x86 forbidden, arm64 only, TCG no KVM (runner reading: runner and guest)
    runner: uname_m=aarch64 runner_label='ubuntu-24.04-arm' qemu_accel=tcg (label is not evidence)
    guest:  abi=arm64-v8a accel=tcg
    accel:  runner and guest agree on tcg
    NOTE CHK-RUNNER-LABEL both files are written by the lane's own scripts: this check proves the record is consistent and says what A12 requires, not that the record is true
    PASS CHK-RUNNER-LABEL runner aarch64 (label 'ubuntu-24.04-arm'), guest arm64-v8a, tcg, no KVM, at /tmp/repo/checks/fixtures/runner-label/pass-control
    PROOF OK: exit 0
--- x86-runner
    A12: x86 forbidden, arm64 only, TCG no KVM (runner reading: runner and guest)
    runner: uname_m=x86_64 runner_label='ubuntu-24.04' qemu_accel=tcg (label is not evidence)
    guest:  abi=arm64-v8a accel=tcg
    accel:  runner and guest agree on tcg
    NOTE CHK-RUNNER-LABEL both files are written by the lane's own scripts: this check proves the record is consistent and says what A12 requires, not that the record is true
    FATAL CHK-RUNNER-LABEL RUNNER-X86 the runner reports uname_m=x86_64; A12 forbids x86, and this check reads that as covering the runner. If the plan means the guest only, --allow-x86-host admits this lane and prints why
    CHK-RUNNER-LABEL: not A12's runner and guest (RUNNER-X86)
    PROOF OK: exit 1 RUNNER-X86
--- other-arch
    A12: x86 forbidden, arm64 only, TCG no KVM (runner reading: runner and guest)
    runner: uname_m=riscv64 runner_label='ubuntu-24.04-arm' qemu_accel=tcg (label is not evidence)
    guest:  abi=arm64-v8a accel=tcg
    accel:  runner and guest agree on tcg
    NOTE CHK-RUNNER-LABEL both files are written by the lane's own scripts: this check proves the record is consistent and says what A12 requires, not that the record is true
    FATAL CHK-RUNNER-LABEL RUNNER-NOT-ARM64 the runner reports uname_m=riscv64; A12 allows arm64 only, and this is neither arm64 nor x86
    CHK-RUNNER-LABEL: not A12's runner and guest (RUNNER-NOT-ARM64)
    PROOF OK: exit 1 RUNNER-NOT-ARM64
--- runner-kvm
    A12: x86 forbidden, arm64 only, TCG no KVM (runner reading: runner and guest)
    runner: uname_m=aarch64 runner_label='ubuntu-24.04-arm' qemu_accel=kvm (label is not evidence)
    guest:  abi=arm64-v8a accel=tcg
    NOTE CHK-RUNNER-LABEL both files are written by the lane's own scripts: this check proves the record is consistent and says what A12 requires, not that the record is true
    FATAL CHK-RUNNER-LABEL RUNNER-KVM the lane's QEMU command line passed qemu_accel=kvm; A12 says TCG, no KVM
    FATAL CHK-RUNNER-LABEL ACCEL-CONFLICT the lane says qemu_accel=kvm on the runner and the guest reports accel=tcg; two declarations about one lane that disagree mean at least one of them is wrong
    CHK-RUNNER-LABEL: not A12's runner and guest (ACCEL-CONFLICT, RUNNER-KVM)
    PROOF OK: exit 1 RUNNER-KVM
--- accel-unknown
    A12: x86 forbidden, arm64 only, TCG no KVM (runner reading: runner and guest)
    runner: uname_m=aarch64 runner_label='ubuntu-24.04-arm' qemu_accel=off (label is not evidence)
    guest:  abi=arm64-v8a accel=tcg
    NOTE CHK-RUNNER-LABEL both files are written by the lane's own scripts: this check proves the record is consistent and says what A12 requires, not that the record is true
    FATAL CHK-RUNNER-LABEL RUNNER-ACCEL-UNKNOWN runner-facts.txt says qemu_accel='off'; the only accels this check can place are tcg, kvm
    CHK-RUNNER-LABEL: not A12's runner and guest (RUNNER-ACCEL-UNKNOWN)
    PROOF OK: exit 1 RUNNER-ACCEL-UNKNOWN
--- guest-x86
    A12: x86 forbidden, arm64 only, TCG no KVM (runner reading: runner and guest)
    runner: uname_m=aarch64 runner_label='ubuntu-24.04-arm' qemu_accel=tcg (label is not evidence)
    guest:  abi=x86_64 accel=tcg
    accel:  runner and guest agree on tcg
    NOTE CHK-RUNNER-LABEL both files are written by the lane's own scripts: this check proves the record is consistent and says what A12 requires, not that the record is true
    FATAL CHK-RUNNER-LABEL GUEST-NOT-ARM64 the guest reports ro.product.cpu.abi=x86_64; A12 forbids an x86 guest
    CHK-RUNNER-LABEL: not A12's runner and guest (GUEST-NOT-ARM64)
    PROOF OK: exit 1 GUEST-NOT-ARM64
--- guest-kvm
    A12: x86 forbidden, arm64 only, TCG no KVM (runner reading: runner and guest)
    runner: uname_m=aarch64 runner_label='ubuntu-24.04-arm' qemu_accel=tcg (label is not evidence)
    guest:  abi=arm64-v8a accel=kvm
    NOTE CHK-RUNNER-LABEL both files are written by the lane's own scripts: this check proves the record is consistent and says what A12 requires, not that the record is true
    FATAL CHK-RUNNER-LABEL GUEST-KVM the guest reports accel=kvm (its kernel printed a kvm-clock source); A12 says TCG, no KVM
    FATAL CHK-RUNNER-LABEL ACCEL-CONFLICT the lane says qemu_accel=tcg on the runner and the guest reports accel=kvm; two declarations about one lane that disagree mean at least one of them is wrong
    CHK-RUNNER-LABEL: not A12's runner and guest (ACCEL-CONFLICT, GUEST-KVM)
    PROOF OK: exit 1 GUEST-KVM
--- accel-conflict
    A12: x86 forbidden, arm64 only, TCG no KVM (runner reading: runner and guest)
    runner: uname_m=aarch64 runner_label='ubuntu-24.04-arm' qemu_accel=tcg (label is not evidence)
    guest:  abi=arm64-v8a accel=kvm
    NOTE CHK-RUNNER-LABEL both files are written by the lane's own scripts: this check proves the record is consistent and says what A12 requires, not that the record is true
    FATAL CHK-RUNNER-LABEL GUEST-KVM the guest reports accel=kvm (its kernel printed a kvm-clock source); A12 says TCG, no KVM
    FATAL CHK-RUNNER-LABEL ACCEL-CONFLICT the lane says qemu_accel=tcg on the runner and the guest reports accel=kvm; two declarations about one lane that disagree mean at least one of them is wrong
    CHK-RUNNER-LABEL: not A12's runner and guest (ACCEL-CONFLICT, GUEST-KVM)
    PROOF OK: exit 1 ACCEL-CONFLICT
--- missing-runner
    A12: x86 forbidden, arm64 only, TCG no KVM (runner reading: runner and guest)
    guest:  abi=arm64-v8a accel=tcg
    NOTE CHK-RUNNER-LABEL both files are written by the lane's own scripts: this check proves the record is consistent and says what A12 requires, not that the record is true
    FATAL CHK-RUNNER-LABEL RUNNER-FACTS-MISSING runner-facts.txt is missing from the lane output: the claims it carries cannot be decided from anything else, and absence is not a pass
    CHK-RUNNER-LABEL: not A12's runner and guest (RUNNER-FACTS-MISSING)
    PROOF OK: exit 1 RUNNER-FACTS-MISSING
--- missing-guest
    A12: x86 forbidden, arm64 only, TCG no KVM (runner reading: runner and guest)
    runner: uname_m=aarch64 runner_label='ubuntu-24.04-arm' qemu_accel=tcg (label is not evidence)
    NOTE CHK-RUNNER-LABEL both files are written by the lane's own scripts: this check proves the record is consistent and says what A12 requires, not that the record is true
    FATAL CHK-RUNNER-LABEL GUEST-FACTS-MISSING guest-facts.txt is missing from the lane output: the claims it carries cannot be decided from anything else, and absence is not a pass
    CHK-RUNNER-LABEL: not A12's runner and guest (GUEST-FACTS-MISSING)
    PROOF OK: exit 1 GUEST-FACTS-MISSING
--- missing-key
    A12: x86 forbidden, arm64 only, TCG no KVM (runner reading: runner and guest)
    guest:  abi=arm64-v8a accel=tcg
    NOTE CHK-RUNNER-LABEL both files are written by the lane's own scripts: this check proves the record is consistent and says what A12 requires, not that the record is true
    FATAL CHK-RUNNER-LABEL FACT-MISSING runner-facts.txt records no qemu_accel; every claim this check decides reads that key, and a key that is absent is not a fact that holds
    CHK-RUNNER-LABEL: not A12's runner and guest (FACT-MISSING)
    PROOF OK: exit 1 FACT-MISSING
--- unparseable
    A12: x86 forbidden, arm64 only, TCG no KVM (runner reading: runner and guest)
    guest:  abi=arm64-v8a accel=tcg
    NOTE CHK-RUNNER-LABEL both files are written by the lane's own scripts: this check proves the record is consistent and says what A12 requires, not that the record is true
    FATAL CHK-RUNNER-LABEL RUNNER-FACTS-UNPARSEABLE runner-facts.txt:1 is not `<key>=<value>`: 'aarch64'
    CHK-RUNNER-LABEL: not A12's runner and guest (RUNNER-FACTS-UNPARSEABLE)
    PROOF OK: exit 1 RUNNER-FACTS-UNPARSEABLE
--- x86-runner --allow-x86-host
    A12: x86 forbidden, arm64 only, TCG no KVM (runner reading: guest only)
    runner: uname_m=x86_64 runner_label='ubuntu-24.04' qemu_accel=tcg (label is not evidence)
    guest:  abi=arm64-v8a accel=tcg
    accel:  runner and guest agree on tcg
    NOTE CHK-RUNNER-LABEL the runner reports x86_64 and --allow-x86-host is set: A12 is being read as a guest-architecture rule, and this run's record says the guest is arm64 under TCG
    NOTE CHK-RUNNER-LABEL both files are written by the lane's own scripts: this check proves the record is consistent and says what A12 requires, not that the record is true
    PASS CHK-RUNNER-LABEL runner x86_64 (label 'ubuntu-24.04'), guest arm64-v8a, tcg, no KVM, at /tmp/repo/checks/fixtures/runner-label/x86-runner
    PROOF OK: exit 0
--- no lane directory
    FATAL CHK-RUNNER-LABEL RUNNER-ARGS /tmp/repo/checks/fixtures/runner-label/does-not-exist is not a directory
    PROOF OK: exit 2 RUNNER-ARGS

14/14 cases behaved
```

## Current run, 2026-12-22, after the flag was removed

```
--- pass-control
    A12: x86 forbidden, arm64 only, TCG no KVM (runner reading: runner and guest, no override)
    runner: uname_m=aarch64 runner_label='ubuntu-24.04-arm' qemu_accel=tcg (label is not evidence)
    guest:  abi=arm64-v8a accel=tcg
    accel:  runner and guest agree on tcg
    NOTE CHK-RUNNER-LABEL both files are written by the lane's own scripts: this check proves the record is consistent and says what A12 requires, not that the record is true
    PASS CHK-RUNNER-LABEL runner aarch64 (label 'ubuntu-24.04-arm'), guest arm64-v8a, tcg, no KVM, at /tmp/lt/checks/fixtures/runner-label/pass-control
    PROOF OK: exit 0
--- x86-runner
    A12: x86 forbidden, arm64 only, TCG no KVM (runner reading: runner and guest, no override)
    runner: uname_m=x86_64 runner_label='ubuntu-24.04' qemu_accel=tcg (label is not evidence)
    guest:  abi=arm64-v8a accel=tcg
    accel:  runner and guest agree on tcg
    NOTE CHK-RUNNER-LABEL both files are written by the lane's own scripts: this check proves the record is consistent and says what A12 requires, not that the record is true
    FATAL CHK-RUNNER-LABEL RUNNER-X86 the runner reports uname_m=x86_64; A12 forbids x86 and Moos ruled that it covers the runner as well as the guest. The control lane moves to an arm64 runner; there is no flag that admits an x86 host
    CHK-RUNNER-LABEL: not A12's runner and guest (RUNNER-X86)
    PROOF OK: exit 1 RUNNER-X86
--- other-arch
    A12: x86 forbidden, arm64 only, TCG no KVM (runner reading: runner and guest, no override)
    runner: uname_m=riscv64 runner_label='ubuntu-24.04-arm' qemu_accel=tcg (label is not evidence)
    guest:  abi=arm64-v8a accel=tcg
    accel:  runner and guest agree on tcg
    NOTE CHK-RUNNER-LABEL both files are written by the lane's own scripts: this check proves the record is consistent and says what A12 requires, not that the record is true
    FATAL CHK-RUNNER-LABEL RUNNER-NOT-ARM64 the runner reports uname_m=riscv64; A12 allows arm64 only, and this is neither arm64 nor x86
    CHK-RUNNER-LABEL: not A12's runner and guest (RUNNER-NOT-ARM64)
    PROOF OK: exit 1 RUNNER-NOT-ARM64
--- runner-kvm
    A12: x86 forbidden, arm64 only, TCG no KVM (runner reading: runner and guest, no override)
    runner: uname_m=aarch64 runner_label='ubuntu-24.04-arm' qemu_accel=kvm (label is not evidence)
    guest:  abi=arm64-v8a accel=tcg
    NOTE CHK-RUNNER-LABEL both files are written by the lane's own scripts: this check proves the record is consistent and says what A12 requires, not that the record is true
    FATAL CHK-RUNNER-LABEL RUNNER-KVM the lane's QEMU command line passed qemu_accel=kvm; A12 says TCG, no KVM
    FATAL CHK-RUNNER-LABEL ACCEL-CONFLICT the lane says qemu_accel=kvm on the runner and the guest reports accel=tcg; two declarations about one lane that disagree mean at least one of them is wrong
    CHK-RUNNER-LABEL: not A12's runner and guest (ACCEL-CONFLICT, RUNNER-KVM)
    PROOF OK: exit 1 RUNNER-KVM
--- accel-unknown
    A12: x86 forbidden, arm64 only, TCG no KVM (runner reading: runner and guest, no override)
    runner: uname_m=aarch64 runner_label='ubuntu-24.04-arm' qemu_accel=off (label is not evidence)
    guest:  abi=arm64-v8a accel=tcg
    NOTE CHK-RUNNER-LABEL both files are written by the lane's own scripts: this check proves the record is consistent and says what A12 requires, not that the record is true
    FATAL CHK-RUNNER-LABEL RUNNER-ACCEL-UNKNOWN runner-facts.txt says qemu_accel='off'; the only accels this check can place are tcg, kvm
    CHK-RUNNER-LABEL: not A12's runner and guest (RUNNER-ACCEL-UNKNOWN)
    PROOF OK: exit 1 RUNNER-ACCEL-UNKNOWN
--- guest-x86
    A12: x86 forbidden, arm64 only, TCG no KVM (runner reading: runner and guest, no override)
    runner: uname_m=aarch64 runner_label='ubuntu-24.04-arm' qemu_accel=tcg (label is not evidence)
    guest:  abi=x86_64 accel=tcg
    accel:  runner and guest agree on tcg
    NOTE CHK-RUNNER-LABEL both files are written by the lane's own scripts: this check proves the record is consistent and says what A12 requires, not that the record is true
    FATAL CHK-RUNNER-LABEL GUEST-NOT-ARM64 the guest reports ro.product.cpu.abi=x86_64; A12 forbids an x86 guest
    CHK-RUNNER-LABEL: not A12's runner and guest (GUEST-NOT-ARM64)
    PROOF OK: exit 1 GUEST-NOT-ARM64
--- guest-kvm
    A12: x86 forbidden, arm64 only, TCG no KVM (runner reading: runner and guest, no override)
    runner: uname_m=aarch64 runner_label='ubuntu-24.04-arm' qemu_accel=tcg (label is not evidence)
    guest:  abi=arm64-v8a accel=kvm
    NOTE CHK-RUNNER-LABEL both files are written by the lane's own scripts: this check proves the record is consistent and says what A12 requires, not that the record is true
    FATAL CHK-RUNNER-LABEL GUEST-KVM the guest reports accel=kvm (its kernel printed a kvm-clock source); A12 says TCG, no KVM
    FATAL CHK-RUNNER-LABEL ACCEL-CONFLICT the lane says qemu_accel=tcg on the runner and the guest reports accel=kvm; two declarations about one lane that disagree mean at least one of them is wrong
    CHK-RUNNER-LABEL: not A12's runner and guest (ACCEL-CONFLICT, GUEST-KVM)
    PROOF OK: exit 1 GUEST-KVM
--- accel-conflict
    A12: x86 forbidden, arm64 only, TCG no KVM (runner reading: runner and guest, no override)
    runner: uname_m=aarch64 runner_label='ubuntu-24.04-arm' qemu_accel=tcg (label is not evidence)
    guest:  abi=arm64-v8a accel=kvm
    NOTE CHK-RUNNER-LABEL both files are written by the lane's own scripts: this check proves the record is consistent and says what A12 requires, not that the record is true
    FATAL CHK-RUNNER-LABEL GUEST-KVM the guest reports accel=kvm (its kernel printed a kvm-clock source); A12 says TCG, no KVM
    FATAL CHK-RUNNER-LABEL ACCEL-CONFLICT the lane says qemu_accel=tcg on the runner and the guest reports accel=kvm; two declarations about one lane that disagree mean at least one of them is wrong
    CHK-RUNNER-LABEL: not A12's runner and guest (ACCEL-CONFLICT, GUEST-KVM)
    PROOF OK: exit 1 ACCEL-CONFLICT
--- missing-runner
    A12: x86 forbidden, arm64 only, TCG no KVM (runner reading: runner and guest, no override)
    guest:  abi=arm64-v8a accel=tcg
    NOTE CHK-RUNNER-LABEL both files are written by the lane's own scripts: this check proves the record is consistent and says what A12 requires, not that the record is true
    FATAL CHK-RUNNER-LABEL RUNNER-FACTS-MISSING runner-facts.txt is missing from the lane output: the claims it carries cannot be decided from anything else, and absence is not a pass
    CHK-RUNNER-LABEL: not A12's runner and guest (RUNNER-FACTS-MISSING)
    PROOF OK: exit 1 RUNNER-FACTS-MISSING
--- missing-guest
    A12: x86 forbidden, arm64 only, TCG no KVM (runner reading: runner and guest, no override)
    runner: uname_m=aarch64 runner_label='ubuntu-24.04-arm' qemu_accel=tcg (label is not evidence)
    NOTE CHK-RUNNER-LABEL both files are written by the lane's own scripts: this check proves the record is consistent and says what A12 requires, not that the record is true
    FATAL CHK-RUNNER-LABEL GUEST-FACTS-MISSING guest-facts.txt is missing from the lane output: the claims it carries cannot be decided from anything else, and absence is not a pass
    CHK-RUNNER-LABEL: not A12's runner and guest (GUEST-FACTS-MISSING)
    PROOF OK: exit 1 GUEST-FACTS-MISSING
--- missing-key
    A12: x86 forbidden, arm64 only, TCG no KVM (runner reading: runner and guest, no override)
    guest:  abi=arm64-v8a accel=tcg
    NOTE CHK-RUNNER-LABEL both files are written by the lane's own scripts: this check proves the record is consistent and says what A12 requires, not that the record is true
    FATAL CHK-RUNNER-LABEL FACT-MISSING runner-facts.txt records no qemu_accel; every claim this check decides reads that key, and a key that is absent is not a fact that holds
    CHK-RUNNER-LABEL: not A12's runner and guest (FACT-MISSING)
    PROOF OK: exit 1 FACT-MISSING
--- unparseable
    A12: x86 forbidden, arm64 only, TCG no KVM (runner reading: runner and guest, no override)
    guest:  abi=arm64-v8a accel=tcg
    NOTE CHK-RUNNER-LABEL both files are written by the lane's own scripts: this check proves the record is consistent and says what A12 requires, not that the record is true
    FATAL CHK-RUNNER-LABEL RUNNER-FACTS-UNPARSEABLE runner-facts.txt:1 is not `<key>=<value>`: 'aarch64'
    CHK-RUNNER-LABEL: not A12's runner and guest (RUNNER-FACTS-UNPARSEABLE)
    PROOF OK: exit 1 RUNNER-FACTS-UNPARSEABLE
--- no lane directory
    FATAL CHK-RUNNER-LABEL RUNNER-ARGS /tmp/lt/checks/fixtures/runner-label/does-not-exist is not a directory
    PROOF OK: exit 2 RUNNER-ARGS

13/13 cases behaved
```
