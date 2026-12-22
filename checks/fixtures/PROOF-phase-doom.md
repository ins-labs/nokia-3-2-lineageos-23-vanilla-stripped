# PROOF: CHK-PHASE-DOOM

A9 is "Phase doom: boot 900 s, settle +1800 s, cap 2700 s", and Moos ruled on 2026-12-22 that a TCG lane settles 300 guest seconds with the fraction stated. The check reads the lane's own `phases.txt` and, when the lane declares one, its `settle-tier.txt`. Each case is a lane directory that breaks one thing, or leaves out the thing that would decide it: a boot over budget, a settle cut short, a phase with no end, a record that goes backwards, a boundary twice, a tier that does not hold up. The passing case comes first.

Run on 2026-12-22 with `bash checks/fixtures/proof_phase_doom.sh` on this tree; the output is the check's own, pasted whole.

```
--- pass-control
    budgets: boot 900s, settle 1800s (the plan's), cap 2700s (A9; boot + settle = 2700s against a 2700s cap)
    tier:   none declared, so settle is held to 1800s
    settle: budget in force 1800s (no tier declared)
    boot:   vm-start 0.0 -> boot-completed 612.4 = 612.4s, budget 900s
    settle: boot-completed 612.4 -> settle-end 2412.4 = 1800.0s, budget 1800s
    cap:    vm-start 0.0 -> settle-end 2412.4 = 2412.4s, cap 2700s (boot+settle envelope; pass-end 2412.4 is outside it)
    order: vm-start@0.0 -> boot-completed@612.4 -> settle-end@2412.4 -> pass-end@2412.4
    anchor: boot-completed.txt agrees with phases.txt at 612.0s
    NOTE CHK-PHASE-DOOM the boot number excludes firmware and pre-kernel time: guest uptime starts at kernel start, and no host clock is borrowed to close that gap (B9)
    PASS CHK-PHASE-DOOM boot 612.4s, settle 1800.0s against 1800s (no tier declared), pass 2412.4s at /tmp/lt/checks/fixtures/phase-doom/pass-control
    PROOF OK: exit 0
--- boot-over
    budgets: boot 900s, settle 1800s (the plan's), cap 2700s (A9; boot + settle = 2700s against a 2700s cap)
    tier:   none declared, so settle is held to 1800s
    settle: budget in force 1800s (no tier declared)
    boot:   vm-start 0.0 -> boot-completed 940.2 = 940.2s, budget 900s
    settle: boot-completed 940.2 -> settle-end 2740.2 = 1800.0s, budget 1800s
    cap:    vm-start 0.0 -> settle-end 2740.2 = 2740.2s, cap 2700s (boot+settle envelope; pass-end 2740.2 is outside it)
    order: vm-start@0.0 -> boot-completed@940.2 -> settle-end@2740.2 -> pass-end@2740.2
    NOTE CHK-PHASE-DOOM the boot number excludes firmware and pre-kernel time: guest uptime starts at kernel start, and no host clock is borrowed to close that gap (B9)
    FATAL CHK-PHASE-DOOM PHASE-BOOT-OVER boot took 940.2s of guest uptime from vm-start to boot-completed, and A9's budget is 900s
    FATAL CHK-PHASE-DOOM PHASE-SETTLE-SHORT settle ran 1800.0s from boot-completed to settle-end, and the budget in force is 1800s (no tier declared); a settle cut short cannot show the system held still
    FATAL CHK-PHASE-DOOM PHASE-CAP-OVER boot+settle ran 2740.2s of guest uptime from vm-start to settle-end, 40.2s over A9's 2700s envelope; the boot alone was 40.2s over its own budget, and with settle fixed at 1800s that overrun lands on the cap
    CHK-PHASE-DOOM: not within A9's phase budgets (PHASE-BOOT-OVER, PHASE-CAP-OVER, PHASE-SETTLE-SHORT)
    PROOF OK: exit 1 PHASE-BOOT-OVER
--- settle-short
    budgets: boot 900s, settle 1800s (the plan's), cap 2700s (A9; boot + settle = 2700s against a 2700s cap)
    tier:   none declared, so settle is held to 1800s
    settle: budget in force 1800s (no tier declared)
    boot:   vm-start 0.0 -> boot-completed 612.4 = 612.4s, budget 900s
    settle: boot-completed 612.4 -> settle-end 1812.4 = 1200.0s, budget 1800s
    cap:    vm-start 0.0 -> settle-end 1812.4 = 1812.4s, cap 2700s (boot+settle envelope; pass-end 1812.4 is outside it)
    order: vm-start@0.0 -> boot-completed@612.4 -> settle-end@1812.4 -> pass-end@1812.4
    NOTE CHK-PHASE-DOOM the boot number excludes firmware and pre-kernel time: guest uptime starts at kernel start, and no host clock is borrowed to close that gap (B9)
    FATAL CHK-PHASE-DOOM PHASE-SETTLE-SHORT settle ran 1200.0s from boot-completed to settle-end, and the budget in force is 1800s (no tier declared); a settle cut short cannot show the system held still
    CHK-PHASE-DOOM: not within A9's phase budgets (PHASE-SETTLE-SHORT)
    PROOF OK: exit 1 PHASE-SETTLE-SHORT
--- settle-end-unknown
    budgets: boot 900s, settle 1800s (the plan's), cap 2700s (A9; boot + settle = 2700s against a 2700s cap)
    tier:   none declared, so settle is held to 1800s
    settle: budget in force 1800s (no tier declared)
    FATAL CHK-PHASE-DOOM PHASE-END-UNKNOWN phases.txt records no settle-end: the phase's end is unknown, and a phase that never ended cannot be shown to have had its budget
    CHK-PHASE-DOOM: not within A9's phase budgets (PHASE-END-UNKNOWN)
    PROOF OK: exit 1 PHASE-END-UNKNOWN
--- cap-over
    budgets: boot 900s, settle 1800s (the plan's), cap 2700s (A9; boot + settle = 2700s against a 2700s cap)
    tier:   none declared, so settle is held to 1800s
    settle: budget in force 1800s (no tier declared)
    boot:   vm-start 0.0 -> boot-completed 612.4 = 612.4s, budget 900s
    settle: boot-completed 612.4 -> settle-end 3012.4 = 2400.0s, budget 1800s
    cap:    vm-start 0.0 -> settle-end 3012.4 = 3012.4s, cap 2700s (boot+settle envelope; pass-end 3012.4 is outside it)
    order: vm-start@0.0 -> boot-completed@612.4 -> settle-end@3012.4 -> pass-end@3012.4
    NOTE CHK-PHASE-DOOM the boot number excludes firmware and pre-kernel time: guest uptime starts at kernel start, and no host clock is borrowed to close that gap (B9)
    FATAL CHK-PHASE-DOOM PHASE-CAP-OVER boot+settle ran 3012.4s of guest uptime from vm-start to settle-end, 312.4s over A9's 2700s envelope
    CHK-PHASE-DOOM: not within A9's phase budgets (PHASE-CAP-OVER)
    PROOF OK: exit 1 PHASE-CAP-OVER
--- cap-envelope
    budgets: boot 900s, settle 1800s (the plan's), cap 2700s (A9; boot + settle = 2700s against a 2700s cap)
    tier:   none declared, so settle is held to 1800s
    settle: budget in force 1800s (no tier declared)
    boot:   vm-start 0.0 -> boot-completed 600.0 = 600.0s, budget 900s
    settle: boot-completed 600.0 -> settle-end 2400.0 = 1800.0s, budget 1800s
    cap:    vm-start 0.0 -> settle-end 2400.0 = 2400.0s, cap 2700s (boot+settle envelope; pass-end 5000.0 is outside it)
    order: vm-start@0.0 -> boot-completed@600.0 -> settle-end@2400.0 -> pass-end@5000.0
    NOTE CHK-PHASE-DOOM the boot number excludes firmware and pre-kernel time: guest uptime starts at kernel start, and no host clock is borrowed to close that gap (B9)
    PASS CHK-PHASE-DOOM boot 600.0s, settle 1800.0s against 1800s (no tier declared), pass 5000.0s at /tmp/lt/checks/fixtures/phase-doom/cap-envelope
    PROOF OK: exit 0
--- order
    budgets: boot 900s, settle 1800s (the plan's), cap 2700s (A9; boot + settle = 2700s against a 2700s cap)
    tier:   none declared, so settle is held to 1800s
    settle: budget in force 1800s (no tier declared)
    boot:   vm-start 0.0 -> boot-completed 612.4 = 612.4s, budget 900s
    settle: boot-completed 612.4 -> settle-end 400.0 = -212.4s, budget 1800s
    cap:    vm-start 0.0 -> settle-end 400.0 = 400.0s, cap 2700s (boot+settle envelope; pass-end 2412.4 is outside it)
    order: vm-start@0.0 -> boot-completed@612.4 -> settle-end@400.0 -> pass-end@2412.4
    NOTE CHK-PHASE-DOOM the boot number excludes firmware and pre-kernel time: guest uptime starts at kernel start, and no host clock is borrowed to close that gap (B9)
    FATAL CHK-PHASE-DOOM PHASE-ORDER settle-end at uptime 400.0 s precedes boot-completed at 612.4 s; the settle phase is inside the boot
    FATAL CHK-PHASE-DOOM PHASE-CLOCK-RESET phases.txt goes backwards between boot-completed (612.4 s) and settle-end (400.0 s): guest uptime resets at a reboot, so these boundaries are not on one clock and their differences mean nothing
    CHK-PHASE-DOOM: not within A9's phase budgets (PHASE-CLOCK-RESET, PHASE-ORDER)
    PROOF OK: exit 1 PHASE-ORDER
--- clock-reset
    budgets: boot 900s, settle 1800s (the plan's), cap 2700s (A9; boot + settle = 2700s against a 2700s cap)
    tier:   none declared, so settle is held to 1800s
    settle: budget in force 1800s (no tier declared)
    boot:   vm-start 0.0 -> boot-completed 612.4 = 612.4s, budget 900s
    settle: boot-completed 612.4 -> settle-end 2412.4 = 1800.0s, budget 1800s
    cap:    vm-start 0.0 -> settle-end 2412.4 = 2412.4s, cap 2700s (boot+settle envelope; pass-end 12.0 is outside it)
    order: vm-start@0.0 -> boot-completed@612.4 -> settle-end@2412.4 -> pass-end@12.0
    NOTE CHK-PHASE-DOOM the boot number excludes firmware and pre-kernel time: guest uptime starts at kernel start, and no host clock is borrowed to close that gap (B9)
    FATAL CHK-PHASE-DOOM PHASE-CLOCK-RESET phases.txt goes backwards between settle-end (2412.4 s) and pass-end (12.0 s): guest uptime resets at a reboot, so these boundaries are not on one clock and their differences mean nothing
    CHK-PHASE-DOOM: not within A9's phase budgets (PHASE-CLOCK-RESET)
    PROOF OK: exit 1 PHASE-CLOCK-RESET
--- missing-file
    budgets: boot 900s, settle 1800s (the plan's), cap 2700s (A9; boot + settle = 2700s against a 2700s cap)
    tier:   none declared, so settle is held to 1800s
    settle: budget in force 1800s (no tier declared)
    FATAL CHK-PHASE-DOOM PHASE-EVIDENCE-MISSING phases.txt is missing from the lane output: A9's three budgets cannot be decided without the boundaries they are measured between
    CHK-PHASE-DOOM: not within A9's phase budgets (PHASE-EVIDENCE-MISSING)
    PROOF OK: exit 1 PHASE-EVIDENCE-MISSING
--- empty
    budgets: boot 900s, settle 1800s (the plan's), cap 2700s (A9; boot + settle = 2700s against a 2700s cap)
    tier:   none declared, so settle is held to 1800s
    settle: budget in force 1800s (no tier declared)
    FATAL CHK-PHASE-DOOM PHASE-EVIDENCE-EMPTY phases.txt holds no boundary line; an empty record is not a phase that ran
    CHK-PHASE-DOOM: not within A9's phase budgets (PHASE-EVIDENCE-EMPTY)
    PROOF OK: exit 1 PHASE-EVIDENCE-EMPTY
--- unparseable
    budgets: boot 900s, settle 1800s (the plan's), cap 2700s (A9; boot + settle = 2700s against a 2700s cap)
    tier:   none declared, so settle is held to 1800s
    settle: budget in force 1800s (no tier declared)
    FATAL CHK-PHASE-DOOM PHASE-UNPARSEABLE phases.txt:1 has no guest uptime in seconds: 'abc'
    CHK-PHASE-DOOM: not within A9's phase budgets (PHASE-UNPARSEABLE)
    PROOF OK: exit 1 PHASE-UNPARSEABLE
--- unknown-phase
    budgets: boot 900s, settle 1800s (the plan's), cap 2700s (A9; boot + settle = 2700s against a 2700s cap)
    tier:   none declared, so settle is held to 1800s
    settle: budget in force 1800s (no tier declared)
    FATAL CHK-PHASE-DOOM PHASE-UNKNOWN phases.txt:2 names phase 'settle-start'; the four this check reads are vm-start, boot-completed, settle-end, pass-end, and an unknown phase is refused rather than skipped
    CHK-PHASE-DOOM: not within A9's phase budgets (PHASE-UNKNOWN)
    PROOF OK: exit 1 PHASE-UNKNOWN
--- duplicate
    budgets: boot 900s, settle 1800s (the plan's), cap 2700s (A9; boot + settle = 2700s against a 2700s cap)
    tier:   none declared, so settle is held to 1800s
    settle: budget in force 1800s (no tier declared)
    FATAL CHK-PHASE-DOOM PHASE-DUPLICATE phases.txt:3 records boot-completed again (first at uptime 612.4 s, now at 700.0 s); two boundaries with one name is a record that cannot say which is the phase's end
    CHK-PHASE-DOOM: not within A9's phase budgets (PHASE-DUPLICATE)
    PROOF OK: exit 1 PHASE-DUPLICATE
--- missing-phase
    budgets: boot 900s, settle 1800s (the plan's), cap 2700s (A9; boot + settle = 2700s against a 2700s cap)
    tier:   none declared, so settle is held to 1800s
    settle: budget in force 1800s (no tier declared)
    FATAL CHK-PHASE-DOOM PHASE-MISSING phases.txt records no vm-start; the budgets A9 measures between these boundaries cannot be placed
    CHK-PHASE-DOOM: not within A9's phase budgets (PHASE-MISSING)
    PROOF OK: exit 1 PHASE-MISSING
--- anchor-conflict
    budgets: boot 900s, settle 1800s (the plan's), cap 2700s (A9; boot + settle = 2700s against a 2700s cap)
    tier:   none declared, so settle is held to 1800s
    settle: budget in force 1800s (no tier declared)
    boot:   vm-start 0.0 -> boot-completed 612.4 = 612.4s, budget 900s
    settle: boot-completed 612.4 -> settle-end 2412.4 = 1800.0s, budget 1800s
    cap:    vm-start 0.0 -> settle-end 2412.4 = 2412.4s, cap 2700s (boot+settle envelope; pass-end 2412.4 is outside it)
    order: vm-start@0.0 -> boot-completed@612.4 -> settle-end@2412.4 -> pass-end@2412.4
    NOTE CHK-PHASE-DOOM the boot number excludes firmware and pre-kernel time: guest uptime starts at kernel start, and no host clock is borrowed to close that gap (B9)
    FATAL CHK-PHASE-DOOM PHASE-ANCHOR-CONFLICT phases.txt puts boot-completed at uptime 612.4 s and boot-completed.txt says 700.0 s; two records of one boundary disagree
    CHK-PHASE-DOOM: not within A9's phase budgets (PHASE-ANCHOR-CONFLICT)
    PROOF OK: exit 1 PHASE-ANCHOR-CONFLICT
--- tcg-300
    budgets: boot 900s, settle 1800s (the plan's), cap 2700s (A9; boot + settle = 2700s against a 2700s cap)
    tier:   tcg, settle budget 300s of the plan's 1800s (fraction 300/1800)
    settle: budget in force 300s (tier tcg, 300/1800 of the plan's settle)
    boot:   vm-start 0.0 -> boot-completed 612.4 = 612.4s, budget 900s
    settle: boot-completed 612.4 -> settle-end 912.4 = 300.0s, budget 300s
    cap:    vm-start 0.0 -> settle-end 912.4 = 912.4s, cap 2700s (boot+settle envelope; pass-end 912.4 is outside it)
    order: vm-start@0.0 -> boot-completed@612.4 -> settle-end@912.4 -> pass-end@912.4
    NOTE CHK-PHASE-DOOM the boot number excludes firmware and pre-kernel time: guest uptime starts at kernel start, and no host clock is borrowed to close that gap (B9)
    PASS CHK-PHASE-DOOM boot 612.4s, settle 300.0s against 300s (tier tcg, 300/1800 of the plan's settle), pass 912.4s at /tmp/lt/checks/fixtures/phase-doom/tcg-300
    PROOF OK: exit 0
--- tcg-1800
    budgets: boot 900s, settle 1800s (the plan's), cap 2700s (A9; boot + settle = 2700s against a 2700s cap)
    tier:   tcg, settle budget 300s of the plan's 1800s (fraction 300/1800)
    settle: budget in force 300s (tier tcg, 300/1800 of the plan's settle)
    boot:   vm-start 0.0 -> boot-completed 612.4 = 612.4s, budget 900s
    settle: boot-completed 612.4 -> settle-end 2412.4 = 1800.0s, budget 300s
    cap:    vm-start 0.0 -> settle-end 2412.4 = 2412.4s, cap 2700s (boot+settle envelope; pass-end 2412.4 is outside it)
    order: vm-start@0.0 -> boot-completed@612.4 -> settle-end@2412.4 -> pass-end@2412.4
    NOTE CHK-PHASE-DOOM the boot number excludes firmware and pre-kernel time: guest uptime starts at kernel start, and no host clock is borrowed to close that gap (B9)
    PASS CHK-PHASE-DOOM boot 612.4s, settle 1800.0s against 300s (tier tcg, 300/1800 of the plan's settle), pass 2412.4s at /tmp/lt/checks/fixtures/phase-doom/tcg-1800
    PROOF OK: exit 0
--- tcg-no-fraction
    budgets: boot 900s, settle 1800s (the plan's), cap 2700s (A9; boot + settle = 2700s against a 2700s cap)
    tier:   none declared, so settle is held to 1800s
    settle: budget in force 1800s (no tier declared)
    boot:   vm-start 0.0 -> boot-completed 612.4 = 612.4s, budget 900s
    settle: boot-completed 612.4 -> settle-end 912.4 = 300.0s, budget 1800s
    cap:    vm-start 0.0 -> settle-end 912.4 = 912.4s, cap 2700s (boot+settle envelope; pass-end 912.4 is outside it)
    order: vm-start@0.0 -> boot-completed@612.4 -> settle-end@912.4 -> pass-end@912.4
    NOTE CHK-PHASE-DOOM the boot number excludes firmware and pre-kernel time: guest uptime starts at kernel start, and no host clock is borrowed to close that gap (B9)
    FATAL CHK-PHASE-DOOM SETTLE-FRACTION-MISSING settle-tier.txt declares tier=tcg, which settles 300s of the plan's 1800s, and states no `fraction`; the shortfall has to be declared, not left for a reader to work out
    FATAL CHK-PHASE-DOOM PHASE-SETTLE-SHORT settle ran 300.0s from boot-completed to settle-end, and the budget in force is 1800s (no tier declared); a settle cut short cannot show the system held still
    CHK-PHASE-DOOM: not within A9's phase budgets (PHASE-SETTLE-SHORT, SETTLE-FRACTION-MISSING)
    PROOF OK: exit 1 SETTLE-FRACTION-MISSING
--- undeclared-300
    budgets: boot 900s, settle 1800s (the plan's), cap 2700s (A9; boot + settle = 2700s against a 2700s cap)
    tier:   none declared, so settle is held to 1800s
    settle: budget in force 1800s (no tier declared)
    boot:   vm-start 0.0 -> boot-completed 612.4 = 612.4s, budget 900s
    settle: boot-completed 612.4 -> settle-end 912.4 = 300.0s, budget 1800s
    cap:    vm-start 0.0 -> settle-end 912.4 = 912.4s, cap 2700s (boot+settle envelope; pass-end 912.4 is outside it)
    order: vm-start@0.0 -> boot-completed@612.4 -> settle-end@912.4 -> pass-end@912.4
    NOTE CHK-PHASE-DOOM the boot number excludes firmware and pre-kernel time: guest uptime starts at kernel start, and no host clock is borrowed to close that gap (B9)
    FATAL CHK-PHASE-DOOM PHASE-SETTLE-SHORT settle ran 300.0s from boot-completed to settle-end, and the budget in force is 1800s (no tier declared); a settle cut short cannot show the system held still
    CHK-PHASE-DOOM: not within A9's phase budgets (PHASE-SETTLE-SHORT)
    PROOF OK: exit 1 PHASE-SETTLE-SHORT
--- tcg-200
    budgets: boot 900s, settle 1800s (the plan's), cap 2700s (A9; boot + settle = 2700s against a 2700s cap)
    tier:   tcg, settle budget 300s of the plan's 1800s (fraction 300/1800)
    settle: budget in force 300s (tier tcg, 300/1800 of the plan's settle)
    boot:   vm-start 0.0 -> boot-completed 612.4 = 612.4s, budget 900s
    settle: boot-completed 612.4 -> settle-end 812.4 = 200.0s, budget 300s
    cap:    vm-start 0.0 -> settle-end 812.4 = 812.4s, cap 2700s (boot+settle envelope; pass-end 812.4 is outside it)
    order: vm-start@0.0 -> boot-completed@612.4 -> settle-end@812.4 -> pass-end@812.4
    NOTE CHK-PHASE-DOOM the boot number excludes firmware and pre-kernel time: guest uptime starts at kernel start, and no host clock is borrowed to close that gap (B9)
    FATAL CHK-PHASE-DOOM PHASE-SETTLE-SHORT settle ran 200.0s from boot-completed to settle-end, and the budget in force is 300s (tier tcg, 300/1800 of the plan's settle); a settle cut short cannot show the system held still
    CHK-PHASE-DOOM: not within A9's phase budgets (PHASE-SETTLE-SHORT)
    PROOF OK: exit 1 PHASE-SETTLE-SHORT
--- tcg-budget-200
    budgets: boot 900s, settle 1800s (the plan's), cap 2700s (A9; boot + settle = 2700s against a 2700s cap)
    tier:   none declared, so settle is held to 1800s
    settle: budget in force 1800s (no tier declared)
    boot:   vm-start 0.0 -> boot-completed 612.4 = 612.4s, budget 900s
    settle: boot-completed 612.4 -> settle-end 912.4 = 300.0s, budget 1800s
    cap:    vm-start 0.0 -> settle-end 912.4 = 912.4s, cap 2700s (boot+settle envelope; pass-end 912.4 is outside it)
    order: vm-start@0.0 -> boot-completed@612.4 -> settle-end@912.4 -> pass-end@912.4
    NOTE CHK-PHASE-DOOM the boot number excludes firmware and pre-kernel time: guest uptime starts at kernel start, and no host clock is borrowed to close that gap (B9)
    FATAL CHK-PHASE-DOOM SETTLE-TIER-BUDGET settle-tier.txt declares tier=tcg with settle_s=200, and that tier's budget is 300s. A lane that names the tier and then sets its own number is taking a budget nobody ruled
    FATAL CHK-PHASE-DOOM PHASE-SETTLE-SHORT settle ran 300.0s from boot-completed to settle-end, and the budget in force is 1800s (no tier declared); a settle cut short cannot show the system held still
    CHK-PHASE-DOOM: not within A9's phase budgets (PHASE-SETTLE-SHORT, SETTLE-TIER-BUDGET)
    PROOF OK: exit 1 SETTLE-TIER-BUDGET
--- tcg-fraction-wrong
    budgets: boot 900s, settle 1800s (the plan's), cap 2700s (A9; boot + settle = 2700s against a 2700s cap)
    tier:   none declared, so settle is held to 1800s
    settle: budget in force 1800s (no tier declared)
    boot:   vm-start 0.0 -> boot-completed 612.4 = 612.4s, budget 900s
    settle: boot-completed 612.4 -> settle-end 912.4 = 300.0s, budget 1800s
    cap:    vm-start 0.0 -> settle-end 912.4 = 912.4s, cap 2700s (boot+settle envelope; pass-end 912.4 is outside it)
    order: vm-start@0.0 -> boot-completed@612.4 -> settle-end@912.4 -> pass-end@912.4
    NOTE CHK-PHASE-DOOM the boot number excludes firmware and pre-kernel time: guest uptime starts at kernel start, and no host clock is borrowed to close that gap (B9)
    FATAL CHK-PHASE-DOOM SETTLE-FRACTION-WRONG settle-tier.txt records fraction=300/900, and the share of the plan's settle this tier takes is 300/1800 (0.1667)
    FATAL CHK-PHASE-DOOM PHASE-SETTLE-SHORT settle ran 300.0s from boot-completed to settle-end, and the budget in force is 1800s (no tier declared); a settle cut short cannot show the system held still
    CHK-PHASE-DOOM: not within A9's phase budgets (PHASE-SETTLE-SHORT, SETTLE-FRACTION-WRONG)
    PROOF OK: exit 1 SETTLE-FRACTION-WRONG
--- tcg-on-kvm
    budgets: boot 900s, settle 1800s (the plan's), cap 2700s (A9; boot + settle = 2700s against a 2700s cap)
    tier:   none declared, so settle is held to 1800s
    settle: budget in force 1800s (no tier declared)
    boot:   vm-start 0.0 -> boot-completed 612.4 = 612.4s, budget 900s
    settle: boot-completed 612.4 -> settle-end 912.4 = 300.0s, budget 1800s
    cap:    vm-start 0.0 -> settle-end 912.4 = 912.4s, cap 2700s (boot+settle envelope; pass-end 912.4 is outside it)
    order: vm-start@0.0 -> boot-completed@612.4 -> settle-end@912.4 -> pass-end@912.4
    NOTE CHK-PHASE-DOOM the boot number excludes firmware and pre-kernel time: guest uptime starts at kernel start, and no host clock is borrowed to close that gap (B9)
    FATAL CHK-PHASE-DOOM SETTLE-TIER-NOT-TCG settle-tier.txt declares tier=tcg and runner-facts.txt says qemu_accel=kvm: the tier is named for the accelerator, and this lane is not running on it
    FATAL CHK-PHASE-DOOM PHASE-SETTLE-SHORT settle ran 300.0s from boot-completed to settle-end, and the budget in force is 1800s (no tier declared); a settle cut short cannot show the system held still
    CHK-PHASE-DOOM: not within A9's phase budgets (PHASE-SETTLE-SHORT, SETTLE-TIER-NOT-TCG)
    PROOF OK: exit 1 SETTLE-TIER-NOT-TCG
--- tier-unknown
    budgets: boot 900s, settle 1800s (the plan's), cap 2700s (A9; boot + settle = 2700s against a 2700s cap)
    tier:   none declared, so settle is held to 1800s
    settle: budget in force 1800s (no tier declared)
    boot:   vm-start 0.0 -> boot-completed 612.4 = 612.4s, budget 900s
    settle: boot-completed 612.4 -> settle-end 912.4 = 300.0s, budget 1800s
    cap:    vm-start 0.0 -> settle-end 912.4 = 912.4s, cap 2700s (boot+settle envelope; pass-end 912.4 is outside it)
    order: vm-start@0.0 -> boot-completed@612.4 -> settle-end@912.4 -> pass-end@912.4
    NOTE CHK-PHASE-DOOM the boot number excludes firmware and pre-kernel time: guest uptime starts at kernel start, and no host clock is borrowed to close that gap (B9)
    FATAL CHK-PHASE-DOOM SETTLE-TIER-UNKNOWN settle-tier.txt declares tier='full'; the tiers this check knows are tcg. An unknown name is refused rather than read as no tier, because a typo would otherwise buy the smaller settle
    FATAL CHK-PHASE-DOOM PHASE-SETTLE-SHORT settle ran 300.0s from boot-completed to settle-end, and the budget in force is 1800s (no tier declared); a settle cut short cannot show the system held still
    CHK-PHASE-DOOM: not within A9's phase budgets (PHASE-SETTLE-SHORT, SETTLE-TIER-UNKNOWN)
    PROOF OK: exit 1 SETTLE-TIER-UNKNOWN
--- tier-unparseable
    budgets: boot 900s, settle 1800s (the plan's), cap 2700s (A9; boot + settle = 2700s against a 2700s cap)
    tier:   none declared, so settle is held to 1800s
    settle: budget in force 1800s (no tier declared)
    boot:   vm-start 0.0 -> boot-completed 612.4 = 612.4s, budget 900s
    settle: boot-completed 612.4 -> settle-end 912.4 = 300.0s, budget 1800s
    cap:    vm-start 0.0 -> settle-end 912.4 = 912.4s, cap 2700s (boot+settle envelope; pass-end 912.4 is outside it)
    order: vm-start@0.0 -> boot-completed@612.4 -> settle-end@912.4 -> pass-end@912.4
    NOTE CHK-PHASE-DOOM the boot number excludes firmware and pre-kernel time: guest uptime starts at kernel start, and no host clock is borrowed to close that gap (B9)
    FATAL CHK-PHASE-DOOM SETTLE-TIER-UNPARSEABLE settle-tier.txt:1 is not `<key>=<value>`: 'tcg 300 300/1800'; the three keys are tier, settle_s, fraction
    FATAL CHK-PHASE-DOOM PHASE-SETTLE-SHORT settle ran 300.0s from boot-completed to settle-end, and the budget in force is 1800s (no tier declared); a settle cut short cannot show the system held still
    CHK-PHASE-DOOM: not within A9's phase budgets (PHASE-SETTLE-SHORT, SETTLE-TIER-UNPARSEABLE)
    PROOF OK: exit 1 SETTLE-TIER-UNPARSEABLE
--- tier-duplicate
    budgets: boot 900s, settle 1800s (the plan's), cap 2700s (A9; boot + settle = 2700s against a 2700s cap)
    tier:   none declared, so settle is held to 1800s
    settle: budget in force 1800s (no tier declared)
    boot:   vm-start 0.0 -> boot-completed 612.4 = 612.4s, budget 900s
    settle: boot-completed 612.4 -> settle-end 912.4 = 300.0s, budget 1800s
    cap:    vm-start 0.0 -> settle-end 912.4 = 912.4s, cap 2700s (boot+settle envelope; pass-end 912.4 is outside it)
    order: vm-start@0.0 -> boot-completed@612.4 -> settle-end@912.4 -> pass-end@912.4
    NOTE CHK-PHASE-DOOM the boot number excludes firmware and pre-kernel time: guest uptime starts at kernel start, and no host clock is borrowed to close that gap (B9)
    FATAL CHK-PHASE-DOOM SETTLE-TIER-DUPLICATE settle-tier.txt:2 records tier again; two values for one declaration is a record that cannot say which budget the lane took
    FATAL CHK-PHASE-DOOM PHASE-SETTLE-SHORT settle ran 300.0s from boot-completed to settle-end, and the budget in force is 1800s (no tier declared); a settle cut short cannot show the system held still
    CHK-PHASE-DOOM: not within A9's phase budgets (PHASE-SETTLE-SHORT, SETTLE-TIER-DUPLICATE)
    PROOF OK: exit 1 SETTLE-TIER-DUPLICATE
--- tier-empty
    budgets: boot 900s, settle 1800s (the plan's), cap 2700s (A9; boot + settle = 2700s against a 2700s cap)
    tier:   none declared, so settle is held to 1800s
    settle: budget in force 1800s (no tier declared)
    boot:   vm-start 0.0 -> boot-completed 612.4 = 612.4s, budget 900s
    settle: boot-completed 612.4 -> settle-end 912.4 = 300.0s, budget 1800s
    cap:    vm-start 0.0 -> settle-end 912.4 = 912.4s, cap 2700s (boot+settle envelope; pass-end 912.4 is outside it)
    order: vm-start@0.0 -> boot-completed@612.4 -> settle-end@912.4 -> pass-end@912.4
    NOTE CHK-PHASE-DOOM the boot number excludes firmware and pre-kernel time: guest uptime starts at kernel start, and no host clock is borrowed to close that gap (B9)
    FATAL CHK-PHASE-DOOM SETTLE-TIER-EMPTY settle-tier.txt records no key; an empty file is not a lane that declared no tier - it is a lane whose declaration says nothing
    FATAL CHK-PHASE-DOOM PHASE-SETTLE-SHORT settle ran 300.0s from boot-completed to settle-end, and the budget in force is 1800s (no tier declared); a settle cut short cannot show the system held still
    CHK-PHASE-DOOM: not within A9's phase budgets (PHASE-SETTLE-SHORT, SETTLE-TIER-EMPTY)
    PROOF OK: exit 1 SETTLE-TIER-EMPTY
--- tier-no-settle-s
    budgets: boot 900s, settle 1800s (the plan's), cap 2700s (A9; boot + settle = 2700s against a 2700s cap)
    tier:   none declared, so settle is held to 1800s
    settle: budget in force 1800s (no tier declared)
    boot:   vm-start 0.0 -> boot-completed 612.4 = 612.4s, budget 900s
    settle: boot-completed 612.4 -> settle-end 912.4 = 300.0s, budget 1800s
    cap:    vm-start 0.0 -> settle-end 912.4 = 912.4s, cap 2700s (boot+settle envelope; pass-end 912.4 is outside it)
    order: vm-start@0.0 -> boot-completed@612.4 -> settle-end@912.4 -> pass-end@912.4
    NOTE CHK-PHASE-DOOM the boot number excludes firmware and pre-kernel time: guest uptime starts at kernel start, and no host clock is borrowed to close that gap (B9)
    FATAL CHK-PHASE-DOOM SETTLE-TIER-KEY settle-tier.txt declares tier=tcg and no numeric `settle_s`; the tier's budget is 300s and the record has to state the number it used
    FATAL CHK-PHASE-DOOM PHASE-SETTLE-SHORT settle ran 300.0s from boot-completed to settle-end, and the budget in force is 1800s (no tier declared); a settle cut short cannot show the system held still
    CHK-PHASE-DOOM: not within A9's phase budgets (PHASE-SETTLE-SHORT, SETTLE-TIER-KEY)
    PROOF OK: exit 1 SETTLE-TIER-KEY
--- tier-stray-key
    budgets: boot 900s, settle 1800s (the plan's), cap 2700s (A9; boot + settle = 2700s against a 2700s cap)
    tier:   none declared, so settle is held to 1800s
    settle: budget in force 1800s (no tier declared)
    boot:   vm-start 0.0 -> boot-completed 612.4 = 612.4s, budget 900s
    settle: boot-completed 612.4 -> settle-end 912.4 = 300.0s, budget 1800s
    cap:    vm-start 0.0 -> settle-end 912.4 = 912.4s, cap 2700s (boot+settle envelope; pass-end 912.4 is outside it)
    order: vm-start@0.0 -> boot-completed@612.4 -> settle-end@912.4 -> pass-end@912.4
    NOTE CHK-PHASE-DOOM the boot number excludes firmware and pre-kernel time: guest uptime starts at kernel start, and no host clock is borrowed to close that gap (B9)
    FATAL CHK-PHASE-DOOM SETTLE-TIER-KEY settle-tier.txt:4 names key 'owner'; this check reads only tier, settle_s, fraction, and a key nothing reads cannot be part of the declaration
    FATAL CHK-PHASE-DOOM PHASE-SETTLE-SHORT settle ran 300.0s from boot-completed to settle-end, and the budget in force is 1800s (no tier declared); a settle cut short cannot show the system held still
    CHK-PHASE-DOOM: not within A9's phase budgets (PHASE-SETTLE-SHORT, SETTLE-TIER-KEY)
    PROOF OK: exit 1 SETTLE-TIER-KEY
--- a declared TCG lane prints the tier and the number
    PROOF OK: tier tcg and 300s are both printed
--- an undeclared lane prints that no tier was declared and 1800
    PROOF OK: no tier and 1800s are both printed
--- pass-control --boot-s 600
    budgets: boot 600s, settle 1800s (the plan's), cap 2700s (A9; boot + settle = 2400s against a 2700s cap)
    tier:   none declared, so settle is held to 1800s
    settle: budget in force 1800s (no tier declared)
    boot:   vm-start 0.0 -> boot-completed 612.4 = 612.4s, budget 600s
    settle: boot-completed 612.4 -> settle-end 2412.4 = 1800.0s, budget 1800s
    cap:    vm-start 0.0 -> settle-end 2412.4 = 2412.4s, cap 2700s (boot+settle envelope; pass-end 2412.4 is outside it)
    order: vm-start@0.0 -> boot-completed@612.4 -> settle-end@2412.4 -> pass-end@2412.4
    anchor: boot-completed.txt agrees with phases.txt at 612.0s
    NOTE CHK-PHASE-DOOM the boot number excludes firmware and pre-kernel time: guest uptime starts at kernel start, and no host clock is borrowed to close that gap (B9)
    FATAL CHK-PHASE-DOOM PHASE-BOOT-OVER boot took 612.4s of guest uptime from vm-start to boot-completed, and A9's budget is 600s
    CHK-PHASE-DOOM: not within A9's phase budgets (PHASE-BOOT-OVER)
    PROOF OK: exit 1 PHASE-BOOT-OVER
--- pass-control --settle-s 2400
    budgets: boot 900s, settle 2400s (the plan's), cap 2700s (A9; boot + settle = 3300s against a 2700s cap)
    tier:   none declared, so settle is held to 2400s
    settle: budget in force 2400s (no tier declared)
    boot:   vm-start 0.0 -> boot-completed 612.4 = 612.4s, budget 900s
    settle: boot-completed 612.4 -> settle-end 2412.4 = 1800.0s, budget 2400s
    cap:    vm-start 0.0 -> settle-end 2412.4 = 2412.4s, cap 2700s (boot+settle envelope; pass-end 2412.4 is outside it)
    order: vm-start@0.0 -> boot-completed@612.4 -> settle-end@2412.4 -> pass-end@2412.4
    anchor: boot-completed.txt agrees with phases.txt at 612.0s
    NOTE CHK-PHASE-DOOM the boot number excludes firmware and pre-kernel time: guest uptime starts at kernel start, and no host clock is borrowed to close that gap (B9)
    FATAL CHK-PHASE-DOOM PHASE-SETTLE-SHORT settle ran 1800.0s from boot-completed to settle-end, and the budget in force is 2400s (no tier declared); a settle cut short cannot show the system held still
    CHK-PHASE-DOOM: not within A9's phase budgets (PHASE-SETTLE-SHORT)
    PROOF OK: exit 1 PHASE-SETTLE-SHORT
--- pass-control --cap-s 2400
    budgets: boot 900s, settle 1800s (the plan's), cap 2400s (A9; boot + settle = 2700s against a 2400s cap)
    tier:   none declared, so settle is held to 1800s
    settle: budget in force 1800s (no tier declared)
    boot:   vm-start 0.0 -> boot-completed 612.4 = 612.4s, budget 900s
    settle: boot-completed 612.4 -> settle-end 2412.4 = 1800.0s, budget 1800s
    cap:    vm-start 0.0 -> settle-end 2412.4 = 2412.4s, cap 2400s (boot+settle envelope; pass-end 2412.4 is outside it)
    order: vm-start@0.0 -> boot-completed@612.4 -> settle-end@2412.4 -> pass-end@2412.4
    anchor: boot-completed.txt agrees with phases.txt at 612.0s
    NOTE CHK-PHASE-DOOM the boot number excludes firmware and pre-kernel time: guest uptime starts at kernel start, and no host clock is borrowed to close that gap (B9)
    FATAL CHK-PHASE-DOOM PHASE-CAP-OVER boot+settle ran 2412.4s of guest uptime from vm-start to settle-end, 12.4s over A9's 2400s envelope
    CHK-PHASE-DOOM: not within A9's phase budgets (PHASE-CAP-OVER)
    PROOF OK: exit 1 PHASE-CAP-OVER
--- no lane directory
    FATAL CHK-PHASE-DOOM PHASE-ARGS /tmp/lt/checks/fixtures/phase-doom/does-not-exist is not a directory
    PROOF OK: exit 2 PHASE-ARGS

35/35 cases behaved
```
