#!/usr/bin/env python3
"""CHK-VERDICT-WRITER: the verdict branch has one writer, and it is the log agent, not the owner.

Plan row C15: "Verdict branch sole writer log agent; owner write = FAIL | check: `verdict-writer`"

The branch's own commits say who wrote them: every commit carries an author and a committer. This
decides that every one of them is the log agent, and that the log agent is a different party from
the lane owner - the assignment C11's probe produces is what makes "different party" checkable
rather than asserted.

The lane's record, in one directory:

  verdict-branch.tsv   checks/capture_verdict_branch.sh on the verdict branch: one line per commit
                       with sha, parent, author name and email, committer name and email, ct, subject
  party-agent.txt      the log agent supervisor's own line, which now also names the git identity it
                       commits as: `HARNESS-PARTY-AGENT uid=<n> user=<name> git_name=<n> git_email=<e>`
  party-probe.txt      C11's assignment: the lane's uid and the agent's uid

What is decided, and from what:

  VERDICT-BRANCH-NOT-RECORDED  no verdict-branch.tsv (exit 2)
  VERDICT-BRANCH-EMPTY         the capture holds no commit (exit 2)
  WRITER-IDENTITY-MISSING      party-agent.txt names no git identity, so nothing can be bound (exit 2)
  WRITER-NO-ASSIGNMENT         no C11 assignment, so the agent's party is not established (exit 2)
  WRITER-SAME-PARTY            the agent's uid is the lane owner's uid: one party, two names
  WRITER-NOT-LOG-AGENT         a commit was authored or committed by someone else. The refusal names
                               the writer, the commit and the branch, because "owner wrote the
                               verdict" is a claim that has to carry its evidence.

usage: check_verdict_writer.py <lane-dir>
exit 0 when the log agent is the branch's only writer, 1 when it is not, 2 when nothing can be decided.
"""
import re
import sys
from pathlib import Path


class Refusal(Exception):
    def __init__(self, code, detail, rc=1):
        super().__init__(f"FATAL CHK-VERDICT-WRITER {code}: {detail}")
        self.rc = rc


def field(pattern, text, group=1):
    m = re.search(pattern, text)
    return m.group(group) if m else None


def main(argv):
    if not argv:
        print("usage: check_verdict_writer.py <lane-dir>", file=sys.stderr)
        return 2
    lane = Path(argv[0])
    capture = lane / "verdict-branch.tsv"
    agent = lane / "party-agent.txt"
    probe = lane / "party-probe.txt"
    if not capture.exists():
        print(f"FATAL CHK-VERDICT-WRITER VERDICT-BRANCH-NOT-RECORDED: {capture} is absent: the verdict "
              "branch was not captured, so who wrote it is unknown")
        return 2
    text = capture.read_text(errors="replace")
    branch = field(r"^# verdict-branch capture: branch=(\S+)", text, 1) or "(unnamed)"
    rows = []
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) < 8:
            print(f"FATAL CHK-VERDICT-WRITER VERDICT-BRANCH-EMPTY: line {number} is not eight columns: {line[:120]}")
            return 2
        rows.append({"line": number, "sha": parts[0], "parent": parts[1], "an": parts[2], "ae": parts[3],
                     "cn": parts[4], "ce": parts[5], "ct": parts[6], "subject": parts[7]})
    if not rows:
        print(f"FATAL CHK-VERDICT-WRITER VERDICT-BRANCH-EMPTY: {capture} holds no commit")
        return 2
    try:
        if not agent.exists():
            raise Refusal("WRITER-IDENTITY-MISSING",
                          f"{agent} is absent: nothing names the git identity the log agent commits as", rc=2)
        agent_text = agent.read_text(errors="replace")
        git_name = field(r"git_name=(\S+)", agent_text)
        git_email = field(r"git_email=(\S+)", agent_text)
        if not git_name or not git_email:
            raise Refusal("WRITER-IDENTITY-MISSING",
                          f"{agent} names no git identity (git_name=, git_email=), so no commit can be "
                          "bound to the agent", rc=2)
        if not probe.exists():
            raise Refusal("WRITER-NO-ASSIGNMENT",
                          f"{probe} is absent: without C11's assignment the agent's party is asserted, not "
                          "established", rc=2)
        probe_text = probe.read_text(errors="replace")
        lane_uid = field(r"party-probe lane_uid=(\d+)", probe_text)
        agent_uid = field(r"party-probe agent uid=(\d+)", probe_text)
        if lane_uid is None or agent_uid is None:
            raise Refusal("WRITER-NO-ASSIGNMENT",
                          f"{probe} has no lane_uid/agent uid pair, so the two parties are not established", rc=2)
        own_uid = field(r"HARNESS-PARTY-AGENT uid=(\d+)", agent_text)
        if own_uid is None:
            raise Refusal("WRITER-IDENTITY-MISSING",
                          f"{agent} carries no HARNESS-PARTY-AGENT uid line, so the identity it names is "
                          "not attached to any process", rc=2)
        if own_uid == lane_uid:
            raise Refusal("WRITER-SAME-PARTY",
                          f"the log agent reports uid {own_uid}, the lane owner's own uid: the verdict branch "
                          f"{branch} would be written and reviewed by one party")
        if own_uid != agent_uid:
            raise Refusal("WRITER-SAME-PARTY",
                          f"the log agent reports uid {own_uid} and C11's assignment says the probe ran as "
                          f"{agent_uid}: the writer and the party the separation was proved for are not one")
        if lane_uid == agent_uid:
            raise Refusal("WRITER-SAME-PARTY",
                          f"the agent runs as uid {agent_uid}, the lane owner's own uid: one party, two names, "
                          f"and the branch {branch} would be its own reviewer")
        for row in rows:
            for role, name, email in (("authored", row["an"], row["ae"]), ("committed", row["cn"], row["ce"])):
                if name == git_name and email == git_email:
                    continue
                raise Refusal("WRITER-NOT-LOG-AGENT",
                              f"{branch}:{row['sha'][:12]} \"{row['subject'][:60]}\" was {role} by "
                              f"{name} <{email}>, and the log agent commits as {git_name} <{git_email}>: "
                              "the verdict branch has a writer that is not the log agent")
    except Refusal as refusal:
        print(str(refusal))
        return refusal.rc
    print(f"verdict branch {branch}: {len(rows)} commit(s), every one authored and committed by "
          f"{git_name} <{git_email}> (uid {agent_uid}, lane owner uid {lane_uid})")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
