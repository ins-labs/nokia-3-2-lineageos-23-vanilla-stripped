# PROOF: CHK-VERDICT-WRITER

C15 is "Verdict branch sole writer log agent; owner write = FAIL". The branch's own commits carry the writer, so the increment is a capture (checks/capture_verdict_branch.sh, one line per commit with author and committer) and a check that binds every one of them to the log agent's identity - the identity C11's probe established as a different party from the lane owner.

Every refusal names the writer and the branch, which is what makes "the owner wrote the verdict" either a fact or a retraction: the owner-authored case prints `verdicts/51023913575:dddddddddddd "verdict cycle 2 PASS" was authored by runner <runner@github.invalid>`, and the proof asserts that string rather than only the exit code.

The capture has its own test, tests/verdict-writer-branch/test_capture.py, which makes two commits in a real repository under two identities and checks the capture reports both, in order, with the parent chain and the tip - 1/1.

Run on 2026-12-22 with `bash checks/fixtures/proof_verdict_writer.sh` on this tree; the output is the check's own, pasted whole.

```
--- ok
    verdict branch verdicts/51023913575: 3 commit(s), every one authored and committed by logagent <logagent@ins-labs.invalid> (uid 1001, lane owner uid 1000)
    PROOF OK: exit 0 -
--- missing
    FATAL CHK-VERDICT-WRITER VERDICT-BRANCH-NOT-RECORDED: /tmp/base14/checks/fixtures/verdict-writer/missing/verdict-branch.tsv is absent: the verdict branch was not captured, so who wrote it is unknown
    PROOF OK: exit 2 VERDICT-BRANCH-NOT-RECORDED
--- no-identity
    FATAL CHK-VERDICT-WRITER WRITER-IDENTITY-MISSING: /tmp/base14/checks/fixtures/verdict-writer/no-identity/party-agent.txt names no git identity (git_name=, git_email=), so no commit can be bound to the agent
    PROOF OK: exit 2 WRITER-IDENTITY-MISSING
--- no-assignment
    FATAL CHK-VERDICT-WRITER WRITER-NO-ASSIGNMENT: /tmp/base14/checks/fixtures/verdict-writer/no-assignment/party-probe.txt is absent: without C11's assignment the agent's party is asserted, not established
    PROOF OK: exit 2 WRITER-NO-ASSIGNMENT
--- same-party
    FATAL CHK-VERDICT-WRITER WRITER-SAME-PARTY: the log agent reports uid 1000, the lane owner's own uid: the verdict branch verdicts/51023913575 would be written and reviewed by one party
    PROOF OK: exit 1 WRITER-SAME-PARTY
--- owner-wrote
    FATAL CHK-VERDICT-WRITER WRITER-NOT-LOG-AGENT: verdicts/51023913575:dddddddddddd "verdict cycle 2 PASS" was authored by runner <runner@github.invalid>, and the log agent commits as logagent <logagent@ins-labs.invalid>: the verdict branch has a writer that is not the log agent
    PROOF OK: exit 1 WRITER-NOT-LOG-AGENT
--- owner-wrote
    FATAL CHK-VERDICT-WRITER WRITER-NOT-LOG-AGENT: verdicts/51023913575:dddddddddddd "verdict cycle 2 PASS" was authored by runner <runner@github.invalid>, and the log agent commits as logagent <logagent@ins-labs.invalid>: the verdict branch has a writer that is not the log agent
    PROOF OK: exit 1 WRITER-NOT-LOG-AGENT
--- committer-owner
    FATAL CHK-VERDICT-WRITER WRITER-NOT-LOG-AGENT: verdicts/51023913575:eeeeeeeeeeee "verdict cycle 1 PASS" was committed by runner <runner@github.invalid>, and the log agent commits as logagent <logagent@ins-labs.invalid>: the verdict branch has a writer that is not the log agent
    PROOF OK: exit 1 WRITER-NOT-LOG-AGENT

proof: 8/8 cases behaved
```

## The capture, against a real repository

```
  capture: ok (two commits, both identities, parent chain, branch and tip)
1/1 cases pass
```
