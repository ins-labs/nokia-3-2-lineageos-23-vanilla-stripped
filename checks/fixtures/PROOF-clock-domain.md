# PROOF: CHK-CLOCK-DOMAIN

B9 is "Host monotonic is only latency clock; guest timestamps never subtracted". No lane change was needed: milestone() already writes the host stamp and the guest uptime side by side in phase-clocks.tsv, and the wait states itself in milestones.txt. checks/check_clock_domain.py decides that record.

The fixtures are on the clocks a real lane showed - the guest running about 1.6x the host, so the same wait reads 811 s on the host and 1295 s on the guest - because a fixture where the two clocks agree cannot tell a host delta from a guest subtraction.

Every refusal names the milestone pair and both clocks: the guest-subtracted case prints the pair, the stated 1295 s, the host delta 811 s and the guest delta 1295.13 s, and the proof asserts those strings rather than only the exit code.

Run on 2026-12-22 with `bash checks/fixtures/proof_clock_domain.sh` on this tree; the output is the check's own, pasted whole.

```
--- ok-host-wait
    clock domain: 4 host-stamped boundaries, host clock monotonic, 1 stated duration(s) are host deltas; no guest subtraction in the record
    PROOF OK: exit 0 -
--- no-wait-lines
    clock domain: 4 host-stamped boundaries, host clock monotonic, 0 stated duration(s) are host deltas; no guest subtraction in the record
    PROOF OK: exit 0 -
--- unobserved-guest
    clock domain: 3 host-stamped boundaries, host clock monotonic, 1 stated duration(s) are host deltas; no guest subtraction in the record
    PROOF OK: exit 0 -
--- not-recorded
    FATAL CHK-CLOCK-DOMAIN CLOCK-NOT-RECORDED: /tmp/base14/checks/fixtures/clock-domain/not-recorded/phase-clocks.tsv is absent: the lane recorded no host clock beside its guest clock, so no duration in it can be placed
    PROOF OK: exit 2 CLOCK-NOT-RECORDED
--- backwards
    FATAL CHK-CLOCK-DOMAIN CLOCK-HOST-BACKWARDS: boot-completed at 2026-12-22T09:31:53Z is followed by settle-start at 2026-12-22T09:20:00Z: the host clock went backwards
    PROOF OK: exit 1 CLOCK-HOST-BACKWARDS
--- guest-subtracted
    FATAL CHK-CLOCK-DOMAIN CLOCK-GUEST-SUBTRACTED: settle-start 2026-12-22T09:31:53Z -> settle-ended 2026-12-22T09:45:24Z: the record states 1295s of host wait; host delta 811s, guest delta 1295.13s - that number is the guest subtraction, not the host's own
    PROOF OK: exit 1 CLOCK-GUEST-SUBTRACTED
--- guest-subtracted
    FATAL CHK-CLOCK-DOMAIN CLOCK-GUEST-SUBTRACTED: settle-start 2026-12-22T09:31:53Z -> settle-ended 2026-12-22T09:45:24Z: the record states 1295s of host wait; host delta 811s, guest delta 1295.13s - that number is the guest subtraction, not the host's own
    PROOF OK: exit 1 CLOCK-GUEST-SUBTRACTED
--- mismatch
    FATAL CHK-CLOCK-DOMAIN CLOCK-DURATION-MISMATCH: settle-start 2026-12-22T09:31:53Z -> settle-ended 2026-12-22T09:45:24Z: the record states 700s of host wait, which is neither the host delta nor the guest's (host delta 811s, guest delta 1295.13s)
    PROOF OK: exit 1 CLOCK-DURATION-MISMATCH

proof: 8/8 cases behaved
```
