# PROOF: CHK-C11-PARTY

C11 is "Cross-party log agent always; same-party = preflight FAIL except 5 recorded experiment attempts". A recorded party field is not proof, so the increment proves the separation: scripts/party-probe.sh creates a dedicated unprivileged user, gives it replies/, denies it logs/, runs a body as that user and records the identity the body actually had; checks/check_c11_party.py binds the uid the write was refused for to the uid the log agent process reports for itself.

WHAT IS NOT PROVED HERE, and a lane has to prove it: useradd actually creating the user, sudo actually starting the body under that uid, and the filesystem refusing the write for that uid. This sandbox runs unprivileged with no sudo, so the probe's own run here ends in "the dedicated user could not be created" - which is the honest local result and is what the shim test is labelled around.

Run on 2026-12-22 with `bash checks/fixtures/proof_c11_party.sh` on this tree; the output is the check's own, pasted whole.

```
--- ok
    party: the lane runs as uid 1000, the agent as uid 1001 (probe and process agree), logs/ refused both writes and replies/ allowed both
    PROOF OK: exit 0 -
--- missing
    FATAL CHK-C11-PARTY PARTY-NOT-RECORDED: /tmp/base14/checks/fixtures/c11-party/missing/party-probe.txt is absent: the lane ran no party probe
    PROOF OK: exit 2 PARTY-NOT-RECORDED
--- not-created
    FATAL CHK-C11-PARTY PARTY-USER-NOT-CREATED: the record says the dedicated user could not be created, so there is no second party to prove
    PROOF OK: exit 1 PARTY-USER-NOT-CREATED
--- same-uid
    FATAL CHK-C11-PARTY PARTY-SAME-UID: the uid the write was refused for is 1000, the lane owner's own: the log agent is the same party as the lane
    PROOF OK: exit 1 PARTY-SAME-UID
--- root-probe
    FATAL CHK-C11-PARTY PARTY-ROOT-PROBE: the probe ran as uid 0: root ignores the modes, so its writes prove nothing
    PROOF OK: exit 1 PARTY-ROOT-PROBE
--- unbound
    FATAL CHK-C11-PARTY PARTY-IDENTITY-UNBOUND: the probe ran as uid 1001 and the agent runs as uid 1002: the refused write and the agent are not one party
    PROOF OK: exit 1 PARTY-IDENTITY-UNBOUND
--- no-agent-line
    FATAL CHK-C11-PARTY PARTY-IDENTITY-UNBOUND: /tmp/base14/checks/fixtures/c11-party/no-agent-line/party-agent.txt is absent: nothing records the uid the log agent itself runs as, so the probe's 1001 is only the probe's word
    PROOF OK: exit 1 PARTY-IDENTITY-UNBOUND
--- mode-writable
    FATAL CHK-C11-PARTY PARTY-MODE-WRONG: logs=755 files=444: the agent's read tree was left writable, so the attempts below prove nothing
    PROOF OK: exit 1 PARTY-MODE-WRONG
--- cross-allowed
    FATAL CHK-C11-PARTY PARTY-CROSS-WRITE-ALLOWED: logs-create was allowed: the agent wrote where it must not
    PROOF OK: exit 1 PARTY-CROSS-WRITE-ALLOWED
--- reply-denied
    FATAL CHK-C11-PARTY PARTY-REPLY-WRITE-DENIED: replies-create was refused: the agent cannot write its own replies
    PROOF OK: exit 1 PARTY-REPLY-WRITE-DENIED
--- not-in-log
    FATAL CHK-C11-PARTY PARTY-NOT-IN-LANE-LOG: the lane's log does not carry this probe line: party-probe user=logagent created=yes command="useradd --system --no-create-home --shell /usr/sbin/nologin logagent"
    PROOF OK: exit 1 PARTY-NOT-IN-LANE-LOG

proof: 11/11 cases behaved
```

## The probe and the check, against shims (root path NOT proved)

```
NOTE: useradd and the real sudo/setuid path are NOT proved here (no root in this sandbox);
      a lane must prove those. What follows is proved against shims.
  shimmed-holds: ok
  shimmed-same-party: ok
2/2 cases pass (shimmed)
```

## What the probe does here, unprivileged and without sudo

```
party-probe user=logagent created=no command="useradd --system --no-create-home --shell /usr/sbin/nologin logagent"
party-probe verdict=FAIL reason=the dedicated user could not be created
exit: 0
```
