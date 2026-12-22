# CHK-PHASE-DOOM, made to refuse

Run on 2026-12-22 with `bash checks/fixtures/proof_phase_doom.sh` on this tree. Every case is a
real lane directory under `checks/fixtures/phase-doom/` holding a phase record and nothing else;
the output is the check's own, pasted whole.

A9 is "Phase doom: boot 900 s, settle +1800 s, cap 2700 s". The plan names the numbers and no
artefact, so the check defines `phases.txt` - `<guest uptime> <phase>` per line, four names,
written by the lane harness as each boundary is crossed - and says so in its own docstring. What
the cases establish:

- **The three budgets, each with its own refusal.** A boot over 900 s (`PHASE-BOOT-OVER`), a
  settle under 1800 s (`PHASE-SETTLE-SHORT`), a pass over 2700 s (`PHASE-CAP-OVER`). The passing
  lane is first, so none of these is a blanket refusal.
- **The phase that never ended.** `settle-end-unknown` is a record with a boot boundary and no
  settle end. That is `PHASE-END-UNKNOWN`, not a pass and not a guess: A9's settle budget is the
  length of a phase, and a phase whose end is unknown has no length.
- **A record that cannot be compared with itself.** A settle end before boot
  (`PHASE-ORDER`), and a record that goes backwards because the guest rebooted and `/proc/uptime`
  reset (`PHASE-CLOCK-RESET`) - the two boundaries are then on different clocks and their
  difference means nothing.
- **Absence and junk.** No `phases.txt` (`PHASE-EVIDENCE-MISSING`), a file with no boundary line
  (`PHASE-EVIDENCE-EMPTY`), an uptime that is not a number (`PHASE-UNPARSEABLE`), a phase name the
  check does not know (`PHASE-UNKNOWN` - refused, not skipped), a boundary recorded twice
  (`PHASE-DUPLICATE`), and a missing `vm-start` (`PHASE-MISSING`).
- **Two records of one boundary.** When A14's `boot-completed.txt` is in the lane as well, it must
  agree with `phases.txt`, or the lane has published two different boot_completed times
  (`PHASE-ANCHOR-CONFLICT`).
- **The budgets are the plan's numbers, not baked-in constants.** The same passing lane fails when
  `--boot-s 600`, `--settle-s 2400` or `--cap-s 2400` is stated, which shows the numbers in force
  are the ones printed on every run.
- **It refuses to run rather than pass.** No lane directory is exit 2 with `PHASE-ARGS`.

What this check cannot decide is in its docstring rather than hidden: guest uptime starts at
kernel start, so a boot measured this way excludes firmware time, and the check will not borrow a
host clock to close the gap (B9). It proves the published record is internally consistent and
inside A9's budgets; it cannot prove the harness wrote the boundaries when they happened.

```
--- pass-control
    budgets: boot 900s, settle 1800s, cap 2700s (A9; boot + settle = 2700s against a 2700s cap)
    boot:   vm-start 0.0 -> boot-completed 612.4 = 612.4s, budget 900s
    settle: boot-completed 612.4 -> settle-end 2412.4 = 1800.0s, budget 1800s
    cap:    vm-start 0.0 -> pass-end 2412.4 = 2412.4s, cap 2700s
    order: vm-start@0.0 -> boot-completed@612.4 -> settle-end@2412.4 -> pass-end@2412.4
    anchor: boot-completed.txt agrees with phases.txt at 612.0s
    NOTE CHK-PHASE-DOOM the boot number excludes firmware and pre-kernel time: guest uptime starts at kernel start, and no host clock is borrowed to close that gap (B9)
    PASS CHK-PHASE-DOOM boot 612.4s, settle 1800.0s, pass 2412.4s at /tmp/repo/checks/fixtures/phase-doom/pass-control
    PROOF OK: exit 0
--- boot-over
    budgets: boot 900s, settle 1800s, cap 2700s (A9; boot + settle = 2700s against a 2700s cap)
    boot:   vm-start 0.0 -> boot-completed 940.2 = 940.2s, budget 900s
    settle: boot-completed 940.2 -> settle-end 2740.2 = 1800.0s, budget 1800s
    cap:    vm-start 0.0 -> pass-end 2740.2 = 2740.2s, cap 2700s
    order: vm-start@0.0 -> boot-completed@940.2 -> settle-end@2740.2 -> pass-end@2740.2
    NOTE CHK-PHASE-DOOM the boot number excludes firmware and pre-kernel time: guest uptime starts at kernel start, and no host clock is borrowed to close that gap (B9)
    FATAL CHK-PHASE-DOOM PHASE-BOOT-OVER boot took 940.2s of guest uptime from vm-start to boot-completed, and A9's budget is 900s
    FATAL CHK-PHASE-DOOM PHASE-SETTLE-SHORT settle ran 1800.0s from boot-completed to settle-end, and A9 gives it 1800s; a settle cut short cannot show the system held still
    FATAL CHK-PHASE-DOOM PHASE-CAP-OVER the pass ran 2740.2s of guest uptime from vm-start to pass-end, 40.2s over A9's 2700s cap; the boot alone was 40.2s over its own budget, and with settle fixed at 1800s that overrun lands on the cap
    CHK-PHASE-DOOM: not within A9's phase budgets (PHASE-BOOT-OVER, PHASE-CAP-OVER, PHASE-SETTLE-SHORT)
    PROOF OK: exit 1 PHASE-BOOT-OVER
--- settle-short
    budgets: boot 900s, settle 1800s, cap 2700s (A9; boot + settle = 2700s against a 2700s cap)
    boot:   vm-start 0.0 -> boot-completed 612.4 = 612.4s, budget 900s
    settle: boot-completed 612.4 -> settle-end 1812.4 = 1200.0s, budget 1800s
    cap:    vm-start 0.0 -> pass-end 1812.4 = 1812.4s, cap 2700s
    order: vm-start@0.0 -> boot-completed@612.4 -> settle-end@1812.4 -> pass-end@1812.4
    NOTE CHK-PHASE-DOOM the boot number excludes firmware and pre-kernel time: guest uptime starts at kernel start, and no host clock is borrowed to close that gap (B9)
    FATAL CHK-PHASE-DOOM PHASE-SETTLE-SHORT settle ran 1200.0s from boot-completed to settle-end, and A9 gives it 1800s; a settle cut short cannot show the system held still
    CHK-PHASE-DOOM: not within A9's phase budgets (PHASE-SETTLE-SHORT)
    PROOF OK: exit 1 PHASE-SETTLE-SHORT
--- settle-end-unknown
    budgets: boot 900s, settle 1800s, cap 2700s (A9; boot + settle = 2700s against a 2700s cap)
    FATAL CHK-PHASE-DOOM PHASE-END-UNKNOWN phases.txt records no settle-end: the phase's end is unknown, and a phase that never ended cannot be shown to have had its budget
    CHK-PHASE-DOOM: not within A9's phase budgets (PHASE-END-UNKNOWN)
    PROOF OK: exit 1 PHASE-END-UNKNOWN
--- cap-over
    budgets: boot 900s, settle 1800s, cap 2700s (A9; boot + settle = 2700s against a 2700s cap)
    boot:   vm-start 0.0 -> boot-completed 612.4 = 612.4s, budget 900s
    settle: boot-completed 612.4 -> settle-end 3012.4 = 2400.0s, budget 1800s
    cap:    vm-start 0.0 -> pass-end 3012.4 = 3012.4s, cap 2700s
    order: vm-start@0.0 -> boot-completed@612.4 -> settle-end@3012.4 -> pass-end@3012.4
    NOTE CHK-PHASE-DOOM the boot number excludes firmware and pre-kernel time: guest uptime starts at kernel start, and no host clock is borrowed to close that gap (B9)
    FATAL CHK-PHASE-DOOM PHASE-CAP-OVER the pass ran 3012.4s of guest uptime from vm-start to pass-end, 312.4s over A9's 2700s cap
    CHK-PHASE-DOOM: not within A9's phase budgets (PHASE-CAP-OVER)
    PROOF OK: exit 1 PHASE-CAP-OVER
--- order
    budgets: boot 900s, settle 1800s, cap 2700s (A9; boot + settle = 2700s against a 2700s cap)
    boot:   vm-start 0.0 -> boot-completed 612.4 = 612.4s, budget 900s
    settle: boot-completed 612.4 -> settle-end 400.0 = -212.4s, budget 1800s
    cap:    vm-start 0.0 -> pass-end 2412.4 = 2412.4s, cap 2700s
    order: vm-start@0.0 -> boot-completed@612.4 -> settle-end@400.0 -> pass-end@2412.4
    NOTE CHK-PHASE-DOOM the boot number excludes firmware and pre-kernel time: guest uptime starts at kernel start, and no host clock is borrowed to close that gap (B9)
    FATAL CHK-PHASE-DOOM PHASE-ORDER settle-end at uptime 400.0 s precedes boot-completed at 612.4 s; the settle phase is inside the boot
    FATAL CHK-PHASE-DOOM PHASE-CLOCK-RESET phases.txt goes backwards between boot-completed (612.4 s) and settle-end (400.0 s): guest uptime resets at a reboot, so these boundaries are not on one clock and their differences mean nothing
    CHK-PHASE-DOOM: not within A9's phase budgets (PHASE-CLOCK-RESET, PHASE-ORDER)
    PROOF OK: exit 1 PHASE-ORDER
--- clock-reset
    budgets: boot 900s, settle 1800s, cap 2700s (A9; boot + settle = 2700s against a 2700s cap)
    boot:   vm-start 0.0 -> boot-completed 612.4 = 612.4s, budget 900s
    settle: boot-completed 612.4 -> settle-end 2412.4 = 1800.0s, budget 1800s
    cap:    vm-start 0.0 -> pass-end 12.0 = 12.0s, cap 2700s
    order: vm-start@0.0 -> boot-completed@612.4 -> settle-end@2412.4 -> pass-end@12.0
    NOTE CHK-PHASE-DOOM the boot number excludes firmware and pre-kernel time: guest uptime starts at kernel start, and no host clock is borrowed to close that gap (B9)
    FATAL CHK-PHASE-DOOM PHASE-CLOCK-RESET phases.txt goes backwards between settle-end (2412.4 s) and pass-end (12.0 s): guest uptime resets at a reboot, so these boundaries are not on one clock and their differences mean nothing
    CHK-PHASE-DOOM: not within A9's phase budgets (PHASE-CLOCK-RESET)
    PROOF OK: exit 1 PHASE-CLOCK-RESET
--- missing-file
    budgets: boot 900s, settle 1800s, cap 2700s (A9; boot + settle = 2700s against a 2700s cap)
    FATAL CHK-PHASE-DOOM PHASE-EVIDENCE-MISSING phases.txt is missing from the lane output: A9's three budgets cannot be decided without the boundaries they are measured between
    CHK-PHASE-DOOM: not within A9's phase budgets (PHASE-EVIDENCE-MISSING)
    PROOF OK: exit 1 PHASE-EVIDENCE-MISSING
--- empty
    budgets: boot 900s, settle 1800s, cap 2700s (A9; boot + settle = 2700s against a 2700s cap)
    FATAL CHK-PHASE-DOOM PHASE-EVIDENCE-EMPTY phases.txt holds no boundary line; an empty record is not a phase that ran
    CHK-PHASE-DOOM: not within A9's phase budgets (PHASE-EVIDENCE-EMPTY)
    PROOF OK: exit 1 PHASE-EVIDENCE-EMPTY
--- unparseable
    budgets: boot 900s, settle 1800s, cap 2700s (A9; boot + settle = 2700s against a 2700s cap)
    FATAL CHK-PHASE-DOOM PHASE-UNPARSEABLE phases.txt:1 has no guest uptime in seconds: 'abc'
    CHK-PHASE-DOOM: not within A9's phase budgets (PHASE-UNPARSEABLE)
    PROOF OK: exit 1 PHASE-UNPARSEABLE
--- unknown-phase
    budgets: boot 900s, settle 1800s, cap 2700s (A9; boot + settle = 2700s against a 2700s cap)
    FATAL CHK-PHASE-DOOM PHASE-UNKNOWN phases.txt:2 names phase 'settle-start'; the four this check reads are vm-start, boot-completed, settle-end, pass-end, and an unknown phase is refused rather than skipped
    CHK-PHASE-DOOM: not within A9's phase budgets (PHASE-UNKNOWN)
    PROOF OK: exit 1 PHASE-UNKNOWN
--- duplicate
    budgets: boot 900s, settle 1800s, cap 2700s (A9; boot + settle = 2700s against a 2700s cap)
    FATAL CHK-PHASE-DOOM PHASE-DUPLICATE phases.txt:3 records boot-completed again (first at uptime 612.4 s, now at 700.0 s); two boundaries with one name is a record that cannot say which is the phase's end
    CHK-PHASE-DOOM: not within A9's phase budgets (PHASE-DUPLICATE)
    PROOF OK: exit 1 PHASE-DUPLICATE
--- missing-phase
    budgets: boot 900s, settle 1800s, cap 2700s (A9; boot + settle = 2700s against a 2700s cap)
    FATAL CHK-PHASE-DOOM PHASE-MISSING phases.txt records no vm-start; the budgets A9 measures between these boundaries cannot be placed
    CHK-PHASE-DOOM: not within A9's phase budgets (PHASE-MISSING)
    PROOF OK: exit 1 PHASE-MISSING
--- anchor-conflict
    budgets: boot 900s, settle 1800s, cap 2700s (A9; boot + settle = 2700s against a 2700s cap)
    boot:   vm-start 0.0 -> boot-completed 612.4 = 612.4s, budget 900s
    settle: boot-completed 612.4 -> settle-end 2412.4 = 1800.0s, budget 1800s
    cap:    vm-start 0.0 -> pass-end 2412.4 = 2412.4s, cap 2700s
    order: vm-start@0.0 -> boot-completed@612.4 -> settle-end@2412.4 -> pass-end@2412.4
    NOTE CHK-PHASE-DOOM the boot number excludes firmware and pre-kernel time: guest uptime starts at kernel start, and no host clock is borrowed to close that gap (B9)
    FATAL CHK-PHASE-DOOM PHASE-ANCHOR-CONFLICT phases.txt puts boot-completed at uptime 612.4 s and boot-completed.txt says 700.0 s; two records of one boundary disagree
    CHK-PHASE-DOOM: not within A9's phase budgets (PHASE-ANCHOR-CONFLICT)
    PROOF OK: exit 1 PHASE-ANCHOR-CONFLICT
--- pass-control --boot-s 600
    budgets: boot 600s, settle 1800s, cap 2700s (A9; boot + settle = 2400s against a 2700s cap)
    boot:   vm-start 0.0 -> boot-completed 612.4 = 612.4s, budget 600s
    settle: boot-completed 612.4 -> settle-end 2412.4 = 1800.0s, budget 1800s
    cap:    vm-start 0.0 -> pass-end 2412.4 = 2412.4s, cap 2700s
    order: vm-start@0.0 -> boot-completed@612.4 -> settle-end@2412.4 -> pass-end@2412.4
    anchor: boot-completed.txt agrees with phases.txt at 612.0s
    NOTE CHK-PHASE-DOOM the boot number excludes firmware and pre-kernel time: guest uptime starts at kernel start, and no host clock is borrowed to close that gap (B9)
    FATAL CHK-PHASE-DOOM PHASE-BOOT-OVER boot took 612.4s of guest uptime from vm-start to boot-completed, and A9's budget is 600s
    CHK-PHASE-DOOM: not within A9's phase budgets (PHASE-BOOT-OVER)
    PROOF OK: exit 1 PHASE-BOOT-OVER
--- pass-control --settle-s 2400
    budgets: boot 900s, settle 2400s, cap 2700s (A9; boot + settle = 3300s against a 2700s cap)
    boot:   vm-start 0.0 -> boot-completed 612.4 = 612.4s, budget 900s
    settle: boot-completed 612.4 -> settle-end 2412.4 = 1800.0s, budget 2400s
    cap:    vm-start 0.0 -> pass-end 2412.4 = 2412.4s, cap 2700s
    order: vm-start@0.0 -> boot-completed@612.4 -> settle-end@2412.4 -> pass-end@2412.4
    anchor: boot-completed.txt agrees with phases.txt at 612.0s
    NOTE CHK-PHASE-DOOM the boot number excludes firmware and pre-kernel time: guest uptime starts at kernel start, and no host clock is borrowed to close that gap (B9)
    FATAL CHK-PHASE-DOOM PHASE-SETTLE-SHORT settle ran 1800.0s from boot-completed to settle-end, and A9 gives it 2400s; a settle cut short cannot show the system held still
    CHK-PHASE-DOOM: not within A9's phase budgets (PHASE-SETTLE-SHORT)
    PROOF OK: exit 1 PHASE-SETTLE-SHORT
--- pass-control --cap-s 2400
    budgets: boot 900s, settle 1800s, cap 2400s (A9; boot + settle = 2700s against a 2400s cap)
    boot:   vm-start 0.0 -> boot-completed 612.4 = 612.4s, budget 900s
    settle: boot-completed 612.4 -> settle-end 2412.4 = 1800.0s, budget 1800s
    cap:    vm-start 0.0 -> pass-end 2412.4 = 2412.4s, cap 2400s
    order: vm-start@0.0 -> boot-completed@612.4 -> settle-end@2412.4 -> pass-end@2412.4
    anchor: boot-completed.txt agrees with phases.txt at 612.0s
    NOTE CHK-PHASE-DOOM the boot number excludes firmware and pre-kernel time: guest uptime starts at kernel start, and no host clock is borrowed to close that gap (B9)
    FATAL CHK-PHASE-DOOM PHASE-CAP-OVER the pass ran 2412.4s of guest uptime from vm-start to pass-end, 12.4s over A9's 2400s cap
    CHK-PHASE-DOOM: not within A9's phase budgets (PHASE-CAP-OVER)
    PROOF OK: exit 1 PHASE-CAP-OVER
--- no lane directory
    FATAL CHK-PHASE-DOOM PHASE-ARGS /tmp/repo/checks/fixtures/phase-doom/does-not-exist is not a directory
    PROOF OK: exit 2 PHASE-ARGS

18/18 cases behaved
```
