# PROOF: CHK-ACL-PROBE

B12 is "Log agent read-only on logs/, writable replies/ only; cross-write probe must fail pre-lane". The lane ran no probe, so the increment is both halves: scripts/acl-probe.sh builds the log agent's tree, takes the write bit off logs/ and its files, and tries the four writes the contract is about before anything is flashed; checks/check_acl_probe.py decides the record it leaves. Each case below is a lane directory with one thing broken.

The probe found its own bug on the first run: a 0555 directory stops entries being created or removed, but a file inside it keeps its own write bit, so appending to logs/seed.txt succeeded. The probe now makes the files read-only too, and the tree line it records carries both modes.

The writer has its own test, tests/acl-probe/test_acl_probe.py, which runs scripts/acl-probe.sh on this host: the four writes behave, every record line is also in the lane's log, and a second run in place still holds and leaves nothing writable - 3/3.

Run on 2026-12-22 with `bash checks/fixtures/proof_acl_probe.sh` on this tree; the output is the check's own, pasted whole.

```
--- ok
    acl probe: logs/ refused create and append, replies/ allowed both, and all 6 record lines are in the lane's log
    PROOF OK: exit 0 -
--- missing
    FATAL CHK-ACL-PROBE ACL-PROBE-MISSING: /tmp/lt/checks/fixtures/acl-probe/missing/acl-probe.txt is absent: the lane ran no pre-lane probe
    PROOF OK: exit 2 ACL-PROBE-MISSING
--- void
    FATAL CHK-ACL-PROBE ACL-PROBE-VOID: the probe ran as root, which ignores the mode bits, so its writes prove nothing
    PROOF OK: exit 1 ACL-PROBE-VOID
--- cross-allowed
    FATAL CHK-ACL-PROBE ACL-CROSS-WRITE-ALLOWED: logs-create was allowed: the log agent could write where it must not
    PROOF OK: exit 1 ACL-CROSS-WRITE-ALLOWED
--- reply-denied
    FATAL CHK-ACL-PROBE ACL-REPLY-WRITE-DENIED: replies-create was refused: the log agent cannot write its own replies
    PROOF OK: exit 1 ACL-REPLY-WRITE-DENIED
--- incomplete
    FATAL CHK-ACL-PROBE ACL-INCOMPLETE: the record has no attempt for logs-append, replies-create, replies-append
    PROOF OK: exit 1 ACL-INCOMPLETE
--- not-in-log
    FATAL CHK-ACL-PROBE ACL-NOT-IN-LANE-LOG: the lane's log does not carry this probe line: acl-probe tree=acl-probe-tree logs=555 files=444 replies=755 uid=1000
    PROOF OK: exit 1 ACL-NOT-IN-LANE-LOG
--- mode-writable
    FATAL CHK-ACL-PROBE ACL-MODE-WRITABLE: logs=755 in the tree line: the probe left a writable logs behind and then reported on it
    PROOF OK: exit 1 ACL-MODE-WRITABLE

proof: 8/8 cases behaved
```

## The probe, on this host

```
  holds: ok
  record: ok
  rerun: ok
3/3 cases pass
```
