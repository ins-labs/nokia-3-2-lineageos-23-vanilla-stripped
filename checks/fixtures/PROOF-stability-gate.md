# CHK-STABILITY-GATE, made to fail one condition at a time

Run on 2026-12-22T06:06:23Z with `bash checks/fixtures/proof_stability_gate.sh` on this
tree. Each scenario is the passing lane with exactly one thing changed, built by
`checks/fixtures/stability-gate/make_lane.py`, and the output is the check's own, pasted whole
(frame verdict lines and NOTEs trimmed to keep the page readable; the check's findings are not).

```
--- pass
    window: 900s after boot_completed, focus streak 60s, census allowance 2s, focus allowance 2s (all from A14 and plan section 5)
    anchor: boot_completed at uptime 712s, window 712..1612s
    pid: 451 samples in window, first=5874 max_gap=2.0s allowance=2s
    focus: 451 samples in window, 451 Settings-focused, surfaces={'settings': 451}, streak_required=60s sample_allowance=2s
    focus: streak 900s at uptime 712..1612 surface=mCurrentFocus=Window{2b1f0a1 u0 com.android.settings/com.android.settings.Settin
    frames: 2 of 2 indexed frames in window
    PASS CHK-STABILITY-GATE all four conditions hold in the window at /tmp/tmp.tPemy82I21/pass
    PROOF OK: exit 0
--- pid-churn
    window: 900s after boot_completed, focus streak 60s, census allowance 2s, focus allowance 2s (all from A14 and plan section 5)
    anchor: boot_completed at uptime 712s, window 712..1612s
    pid: 451 samples in window, first=5874 max_gap=2.0s allowance=2s
    focus: 451 samples in window, 451 Settings-focused, surfaces={'settings': 451}, streak_required=60s sample_allowance=2s
    focus: streak 900s at uptime 712..1612 surface=mCurrentFocus=Window{2b1f0a1 u0 com.android.settings/com.android.settings.Settin
    frames: 2 of 2 indexed frames in window
    FATAL CHK-STABILITY-GATE PID-CHURN system_server pid changed between uptime 1198 s and 1200 s: 5874 -> 8857 (window starts 712 s)
    CHK-STABILITY-GATE: not stable (PID-CHURN)
    PROOF OK: exit 1 PID-CHURN
--- pid-absent
    window: 900s after boot_completed, focus streak 60s, census allowance 2s, focus allowance 2s (all from A14 and plan section 5)
    anchor: boot_completed at uptime 712s, window 712..1612s
    pid: 451 samples in window, first=absent max_gap=2.0s allowance=2s
    focus: 451 samples in window, 451 Settings-focused, surfaces={'settings': 451}, streak_required=60s sample_allowance=2s
    focus: streak 900s at uptime 712..1612 surface=mCurrentFocus=Window{2b1f0a1 u0 com.android.settings/com.android.settings.Settin
    frames: 2 of 2 indexed frames in window
    FATAL CHK-STABILITY-GATE PID-NEVER-PRESENT `pidof system_server` answered nothing at all 451 times across the window 712..1612 s: a framework that never ran cannot be shown to have held one pid
    CHK-STABILITY-GATE: not stable (PID-NEVER-PRESENT)
    PROOF OK: exit 1 PID-NEVER-PRESENT
--- census-gap
    window: 900s after boot_completed, focus streak 60s, census allowance 2s, focus allowance 2s (all from A14 and plan section 5)
    anchor: boot_completed at uptime 712s, window 712..1612s
    pid: 400 samples in window, first=5874 max_gap=104.0s allowance=2s
    focus: 451 samples in window, 451 Settings-focused, surfaces={'settings': 451}, streak_required=60s sample_allowance=2s
    focus: streak 900s at uptime 712..1612 surface=mCurrentFocus=Window{2b1f0a1 u0 com.android.settings/com.android.settings.Settin
    frames: 2 of 2 indexed frames in window
    FATAL CHK-STABILITY-GATE PID-CENSUS-GAP no pid sample between uptime 998 and 1102 s (104.0s); the plan's census is every 2s, so this interval is unobserved
    CHK-STABILITY-GATE: not stable (PID-CENSUS-GAP)
    PROOF OK: exit 1 PID-CENSUS-GAP
--- census-short
    window: 900s after boot_completed, focus streak 60s, census allowance 2s, focus allowance 2s (all from A14 and plan section 5)
    anchor: boot_completed at uptime 712s, window 712..1612s
    pid: 345 samples in window, first=5874 max_gap=2.0s allowance=2s
    focus: 451 samples in window, 451 Settings-focused, surfaces={'settings': 451}, streak_required=60s sample_allowance=2s
    focus: streak 900s at uptime 712..1612 surface=mCurrentFocus=Window{2b1f0a1 u0 com.android.settings/com.android.settings.Settin
    frames: 2 of 2 indexed frames in window
    FATAL CHK-STABILITY-GATE CENSUS-SHORT the census covers 712..1400 s uptime and the window is 712..1612: the pid was not observed for all 900 s
    CHK-STABILITY-GATE: not stable (CENSUS-SHORT)
    PROOF OK: exit 1 CENSUS-SHORT
--- focus-short
    window: 900s after boot_completed, focus streak 60s, census allowance 2s, focus allowance 2s (all from A14 and plan section 5)
    anchor: boot_completed at uptime 712s, window 712..1612s
    pid: 451 samples in window, first=5874 max_gap=2.0s allowance=2s
    focus: 451 samples in window, 25 Settings-focused, surfaces={'settings': 25, 'FallbackHome': 426}, streak_required=60s sample_allowance=2s
    frames: 2 of 2 indexed frames in window
    FATAL CHK-STABILITY-GATE FOCUS-STREAK-SHORT longest continuous Settings focus is 48s at uptime 712..760 (25 samples), want 60s
    CHK-STABILITY-GATE: not stable (FOCUS-STREAK-SHORT)
    PROOF OK: exit 1 FOCUS-STREAK-SHORT
--- focus-fallback
    window: 900s after boot_completed, focus streak 60s, census allowance 2s, focus allowance 2s (all from A14 and plan section 5)
    anchor: boot_completed at uptime 712s, window 712..1612s
    pid: 451 samples in window, first=5874 max_gap=2.0s allowance=2s
    focus: 451 samples in window, 0 Settings-focused, surfaces={'FallbackHome': 451}, streak_required=60s sample_allowance=2s
    frames: 2 of 2 indexed frames in window
    FATAL CHK-STABILITY-GATE FOCUS-NEVER-SETTINGS no sample in the window is com.android.settings focused; surfaces seen: FallbackHomex451
    CHK-STABILITY-GATE: not stable (FOCUS-NEVER-SETTINGS)
    PROOF OK: exit 1 FOCUS-NEVER-SETTINGS
--- anr-frame
    window: 900s after boot_completed, focus streak 60s, census allowance 2s, focus allowance 2s (all from A14 and plan section 5)
    anchor: boot_completed at uptime 712s, window 712..1612s
    pid: 451 samples in window, first=5874 max_gap=2.0s allowance=2s
    focus: 451 samples in window, 451 Settings-focused, surfaces={'settings': 451}, streak_required=60s sample_allowance=2s
    focus: streak 900s at uptime 712..1612 surface=mCurrentFocus=Window{2b1f0a1 u0 com.android.settings/com.android.settings.Settin
    frames: 2 of 2 indexed frames in window
    FATAL CHK-STABILITY-GATE ANR-FRAME frames/dialog-over-page.png at uptime 1100 s shows a card on a drawn page (sha256 c5c8ed13c339748da3aa47c1fefaa4b916214f49a22f20d7ef30b721a1ca5eab): dialog-over-page: a bright centred card sits on a drawn page
    CHK-STABILITY-GATE: not stable (ANR-FRAME)
    PROOF OK: exit 1 ANR-FRAME
--- no-page
    window: 900s after boot_completed, focus streak 60s, census allowance 2s, focus allowance 2s (all from A14 and plan section 5)
    anchor: boot_completed at uptime 712s, window 712..1612s
    pid: 451 samples in window, first=5874 max_gap=2.0s allowance=2s
    focus: 451 samples in window, 451 Settings-focused, surfaces={'settings': 451}, streak_required=60s sample_allowance=2s
    focus: streak 900s at uptime 712..1612 surface=mCurrentFocus=Window{2b1f0a1 u0 com.android.settings/com.android.settings.Settin
    frames: 1 of 1 indexed frames in window
    FATAL CHK-STABILITY-GATE PIXELS-NO-SETTINGS-PAGE no frame in the window is a drawn page with no centred card ({'pass': 0, 'dialog': 0, 'no-page': 1, 'bad-file': 0} over 1 frames): the pixels condition has no passing frame
    CHK-STABILITY-GATE: not stable (PIXELS-NO-SETTINGS-PAGE)
    PROOF OK: exit 1 PIXELS-NO-SETTINGS-PAGE
--- hash-mismatch
    window: 900s after boot_completed, focus streak 60s, census allowance 2s, focus allowance 2s (all from A14 and plan section 5)
    anchor: boot_completed at uptime 712s, window 712..1612s
    pid: 451 samples in window, first=5874 max_gap=2.0s allowance=2s
    focus: 451 samples in window, 451 Settings-focused, surfaces={'settings': 451}, streak_required=60s sample_allowance=2s
    focus: streak 900s at uptime 712..1612 surface=mCurrentFocus=Window{2b1f0a1 u0 com.android.settings/com.android.settings.Settin
    frames: 1 of 1 indexed frames in window
    FATAL CHK-STABILITY-GATE FRAME-HASH-MISMATCH frames/index.txt:1 records 0000000000000000000000000000000000000000000000000000000000000000 for frames/clean-page-f.png and the file hashes to 96d564ed42db16410953c0b42a63a578d98d7d13a636d839762b183e3a215e26; the verdict would not be on that frame's bytes
    CHK-STABILITY-GATE: not stable (FRAME-HASH-MISMATCH)
    PROOF OK: exit 1 FRAME-HASH-MISMATCH
--- no-anchor
    window: 900s after boot_completed, focus streak 60s, census allowance 2s, focus allowance 2s (all from A14 and plan section 5)
    FATAL CHK-STABILITY-GATE ANCHOR-MISSING boot_completed anchor boot-completed.txt is missing from the lane output
    CHK-STABILITY-GATE: not stable (ANCHOR-MISSING)
    PROOF OK: exit 1 ANCHOR-MISSING
--- frames-empty
    window: 900s after boot_completed, focus streak 60s, census allowance 2s, focus allowance 2s (all from A14 and plan section 5)
    anchor: boot_completed at uptime 712s, window 712..1612s
    pid: 451 samples in window, first=5874 max_gap=2.0s allowance=2s
    focus: 451 samples in window, 451 Settings-focused, surfaces={'settings': 451}, streak_required=60s sample_allowance=2s
    focus: streak 900s at uptime 712..1612 surface=mCurrentFocus=Window{2b1f0a1 u0 com.android.settings/com.android.settings.Settin
    FATAL CHK-STABILITY-GATE FRAMES-EMPTY frames/index.txt lists no frame; the pixels condition and the ANR-frame condition have nothing to judge
    CHK-STABILITY-GATE: not stable (FRAMES-EMPTY)
    PROOF OK: exit 1 FRAMES-EMPTY

12/12 scenarios behaved
```
