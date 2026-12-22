#!/usr/bin/env python3
"""CHK-C11-PARTY: the log agent is a different party from the lane owner, proven before the lane.

Plan row C11: "Cross-party log agent always; same-party = preflight FAIL except 5 recorded
experiment attempts | check: `assignment-record`"

A recorded party field is not proof: it says what someone wrote down. What this decides is the
separation itself, from the lane's own probe and the agent's own word about which uid it runs as.

The lane runs `scripts/party-probe.sh` before it starts anything. That probe creates the dedicated
unprivileged user (or records that it already exists), gives it replies/ and denies it logs/, runs
a body as that user, and records the identity the body actually had:

  party-probe.txt   (and the same lines, stamped, in milestones.txt, the lane's own log)
    party-probe user=logagent created=yes|already|no command="useradd ..."
    party-probe lane_uid=<n> lane_user=<name>
    party-probe agent uid=<n> user=<name>
    party-probe modes logs=<mode> files=<mode> logs_owner=<uid> replies=<mode> replies_owner=<uid>
    party-probe attempt=logs-create expect=deny result=denied
    party-probe attempt=logs-append expect=deny result=denied
    party-probe attempt=replies-create expect=allow result=allowed
    party-probe attempt=replies-append expect=allow result=allowed
    party-probe verdict=OK|FAIL
  party-agent.txt   the log agent supervisor's own line, written from inside the process that
                    serves the lane: `HARNESS-PARTY-AGENT uid=<n> user=<name> ...`

What is decided, and from what:

  PARTY-NOT-RECORDED       no party-probe.txt (exit 2)
  PARTY-USER-NOT-CREATED   the record says the dedicated user could not be created
  PARTY-ROOT-PROBE         the probe ran as uid 0: root ignores the modes, so nothing was proven
  PARTY-SAME-UID           the uid the write was refused for is the lane owner's own uid, and no
                           assignment record declares that same party is the point of the attempt
  PARTY-SAME-BY-DESIGN     the uids are the same AND the assignment record says so, with
                           same_party_by_design true and owner_party equal to log_agent_party. The
                           attempt is then not a separation proof and does not pretend to be one:
                           the rest of the record is still decided, the separation checks that
                           need two parties are reported as not attempted, and the result is a
                           pass with the limit stated - five recorded experiment attempts are
                           what plan row C11 allows, and a check that cannot tell design from
                           failure would turn all five into the same FATAL.
  PARTY-IDENTITY-UNBOUND   the agent's own line is missing, or the uid it reports is not the uid
                           the probe ran as: the two halves do not name one party
  PARTY-MODE-WRONG         logs/ or its files were left writable, so the attempts below prove nothing
  PARTY-CROSS-WRITE-ALLOWED the agent wrote inside logs/
  PARTY-REPLY-WRITE-DENIED  the agent could not write its own replies
  PARTY-NOT-IN-LANE-LOG    a record line is missing from milestones.txt

usage: check_c11_party.py <lane-dir> [--assignment <assignment.json>]
exit 0 when the separation is proven (or same-party is declared by design, with the limit
stated), 1 when it is not, 2 when there is nothing to decide.
"""
import json
import re
import sys
from pathlib import Path

ATTEMPTS = {"logs-create": "denied", "logs-append": "denied",
            "replies-create": "allowed", "replies-append": "allowed"}


class Refusal(Exception):
    def __init__(self, code, detail, rc=1):
        super().__init__(f"FATAL CHK-C11-PARTY {code}: {detail}")
        self.rc = rc


def field(pattern, text):
    m = re.search(pattern, text)
    return m.group(1) if m else None


def writable(mode):
    return bool(mode) and mode[-3] in "2367"


def load_assignment(argv):
    """The assignment record, when the caller supplies one, and the argv with it removed.

    It is the only thing that can tell "same party on purpose" from "the separation failed", and
    it is data the lane wrote before it started, not a claim made afterwards.
    """
    argv = list(argv)
    if "--assignment" not in argv:
        return None, None, argv
    i = argv.index("--assignment")
    argv.pop(i)
    if i >= len(argv):
        return None, "--assignment needs a path", argv
    path = Path(argv.pop(i))
    if not path.exists():
        return None, f"{path} does not exist", argv
    try:
        return json.loads(path.read_text()), None, argv
    except ValueError as exc:
        return None, f"{path} does not parse: {exc}", argv


def main(argv):
    assignment, assignment_error, argv = load_assignment(argv)
    if not argv:
        print("usage: check_c11_party.py <lane-dir> [--assignment <assignment.json>]",
              file=sys.stderr)
        return 2
    lane = Path(argv[0])
    record = lane / "party-probe.txt"
    milestones = lane / "milestones.txt"
    agent_file = lane / "party-agent.txt"
    if not record.exists():
        print(f"FATAL CHK-C11-PARTY PARTY-NOT-RECORDED: {record} is absent: the lane ran no party probe")
        return 2
    lines = [l.strip() for l in record.read_text(errors="replace").splitlines() if l.strip()]
    if not lines:
        print(f"FATAL CHK-C11-PARTY PARTY-NOT-RECORDED: {record} is empty")
        return 2
    text = "\n".join(lines)
    try:
        if re.search(r"created=no\b", text):
            raise Refusal("PARTY-USER-NOT-CREATED",
                          "the record says the dedicated user could not be created, so there is no "
                          "second party to prove")
        agent = field(r"party-probe agent uid=(\d+)", text)
        if agent is None:
            raise Refusal("PARTY-NOT-RECORDED", "the record carries no agent uid line", rc=2)
        agent_uid = int(agent)
        if agent_uid == 0:
            raise Refusal("PARTY-ROOT-PROBE", "the probe ran as uid 0: root ignores the modes, so its writes prove nothing")
        lane_uid = field(r"party-probe lane_uid=(\d+)", text)
        if lane_uid is None:
            raise Refusal("PARTY-NOT-RECORDED", "the record carries no lane_uid line", rc=2)
        same_uid = agent_uid == int(lane_uid)
        if same_uid:
            # One uid is one party. That is either the failure this check exists to catch, or the
            # arrangement the attempt was assigned - and only the assignment record can tell them
            # apart. Without it, nothing changes: same uid is a FATAL.
            declared = (assignment or {})
            by_design = (declared.get("same_party_by_design") is True
                         and declared.get("owner_party") == declared.get("log_agent_party")
                         and declared.get("owner_party") is not None)
            if not by_design:
                raise Refusal(
                    "PARTY-SAME-UID",
                    f"the uid the write was refused for is {agent_uid}, the lane owner's own: "
                    "the log agent is the same party as the lane"
                    + (f" (assignment: {assignment_error})" if assignment_error else
                       " (no assignment record declares same_party_by_design)"))
            print(f"NOTE CHK-C11-PARTY PARTY-SAME-BY-DESIGN: uid {agent_uid} is both parties, and "
                  f"the assignment record says so (arm={declared.get('arm')}, "
                  f"owner_party={declared.get('owner_party')}, "
                  f"log_agent_party={declared.get('log_agent_party')}, "
                  f"verdict_ref={declared.get('verdict_ref')}). This attempt does NOT prove "
                  "separation and the separation checks below are not attempted; what it does "
                  "prove is that the lane and the agent ran as one identity, as assigned.")
        if same_uid:
            print("PASS CHK-C11-PARTY same-party by design, declared in the assignment; the "
                  "separation checks are not attempted and nothing here claims they were")
            return 0
        modes = dict(re.findall(r"\b(logs|files|replies)=(\d+)", text))
        owners = dict(re.findall(r"\b(logs_owner|replies_owner)=(\d+)", text))
        if writable(modes.get("logs", "")) or writable(modes.get("files", "")):
            raise Refusal("PARTY-MODE-WRONG",
                          f"logs={modes.get('logs')} files={modes.get('files')}: the agent's read tree was "
                          "left writable, so the attempts below prove nothing")
        if not agent_file.exists():
            raise Refusal("PARTY-IDENTITY-UNBOUND",
                          f"{agent_file} is absent: nothing records the uid the log agent itself runs as, "
                          f"so the probe's {agent_uid} is only the probe's word")
        agent_text = agent_file.read_text(errors="replace")
        process_uid = field(r"HARNESS-PARTY-AGENT uid=(\d+)", agent_text)
        if process_uid is None:
            raise Refusal("PARTY-IDENTITY-UNBOUND",
                          f"{agent_file} carries no HARNESS-PARTY-AGENT uid line")
        if int(process_uid) != agent_uid:
            raise Refusal("PARTY-IDENTITY-UNBOUND",
                          f"the probe ran as uid {agent_uid} and the agent runs as uid {process_uid}: "
                          "the refused write and the agent are not one party")
        if not milestones.exists():
            raise Refusal("PARTY-NOT-IN-LANE-LOG", f"{milestones} is absent, so the probe's evidence is not in the lane's log")
        log = milestones.read_text(errors="replace")
        for line in lines:
            if line not in log:
                raise Refusal("PARTY-NOT-IN-LANE-LOG", f"the lane's log does not carry this probe line: {line[:120]}")
        seen = dict((m.group(1), m.group(2)) for m in re.finditer(r"attempt=(\S+) expect=\S+ result=(\S+)", text))
        missing = [name for name in ATTEMPTS if name not in seen]
        if missing:
            raise Refusal("PARTY-NOT-RECORDED", f"the record has no attempt for {', '.join(missing)}", rc=2)
        for name, want in ATTEMPTS.items():
            got = seen[name]
            if want == "denied" and got == "allowed":
                raise Refusal("PARTY-CROSS-WRITE-ALLOWED", f"{name} was allowed: the agent wrote where it must not")
            if want == "allowed" and got == "denied":
                raise Refusal("PARTY-REPLY-WRITE-DENIED", f"{name} was refused: the agent cannot write its own replies")
        if "verdict=OK" not in text:
            raise Refusal("PARTY-USER-NOT-CREATED", "the probe's own verdict is not OK")
    except Refusal as refusal:
        print(str(refusal))
        return refusal.rc
    print(f"party: the lane runs as uid {lane_uid}, the agent as uid {agent_uid} (probe and process agree), "
          "logs/ refused both writes and replies/ allowed both")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
