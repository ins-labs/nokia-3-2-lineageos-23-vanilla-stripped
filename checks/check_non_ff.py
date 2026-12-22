#!/usr/bin/env python3
"""CHK-NON-FF-DENY: a branch advanced only by fast-forward, or it is refused.

Plan row C3 (`moos-labs/gsi-boot-review`, RULES.md at fc1d9764):

  "Fast-forward only; force-push/amend/rebase/squash/truncate = tampering = FAIL"

The plan names a check and no artefact. The decision needs two facts: the tip the ledger recorded,
and the tip the branch has now. `checks/capture_ff_chain.sh` asks git the one question that needs
git - is the recorded tip an ancestor of the new one - and writes the chain the branch gained. This
check reads that capture and never touches a repository, so the same capture decides the same way
after the branch is gone.

    # non-ff capture: branch=<name> recorded_tip=<sha> new_tip=<sha> ancestor=<yes|no>
    <sha> <parent> <ct> <subject>

What it decides:

  - **ancestor=yes**: every commit that was on the branch is still on it. PASS, whatever else the
    branch did - a fast-forward is the only way a branch is allowed to move, and this is what that
    looks like from outside.
  - **ancestor=no**: commits that were there are gone. FAIL `NON-FF-DENY`, naming the recorded tip,
    the new tip, and the first commit the branch now has that the recorded tip did not reach. It
    does not say who did it or why: a rebase and a rewrite are the same shape from the graph, and
    this check refuses the shape, not the person.
  - **recorded tip absent from the repository** (`new_tip=missing` or the recorded tip is not a
    commit git can resolve): `NON-FF-UNKNOWN`, exit 2. Not a pass: a branch that cannot answer the
    question is not a branch that answered it well.
  - **capture malformed**: exit 2, `NON-FF-CAPTURE`.

What it does not prove: that the commits are the *right* commits, that their contents are
unchanged, or that nobody amended before the ledger recorded the tip. It proves that from the
recorded tip forward nothing was removed - one property, decided on the graph.

Exit: 0 fast-forward (or no advance), 1 the branch lost commits, 2 nothing to decide.
"""
import json
import re
import sys

ID = "CHK-NON-FF-DENY"
HEADER = re.compile(r"^#\s*non-ff capture: branch=(?P<branch>\S*) recorded_tip=(?P<rec>\S+) "
                    r"new_tip=(?P<new>\S+) ancestor=(?P<anc>\S+)\s*$")
ROW = re.compile(r"^(?P<sha>[0-9a-f]{7,40}) (?P<parent>[0-9a-f]{0,40}(?: [0-9a-f]{7,40})*) "
                 r"(?P<ct>\d+) (?P<subject>.*)$")


def main(argv):
    path, want_json = None, False
    for a in argv:
        if a in ("-h", "--help"):
            print(__doc__)
            return 0
        if a == "--json":
            want_json = True
        elif a.startswith("-"):
            print(f"FATAL {ID} NON-FF-ARGS unknown argument {a!r}", file=sys.stderr)
            return 2
        elif path is None:
            path = a
        else:
            print(f"FATAL {ID} NON-FF-ARGS more than one capture given", file=sys.stderr)
            return 2
    if path is None:
        print(f"FATAL {ID} NON-FF-ARGS no capture given", file=sys.stderr)
        return 2
    try:
        text = sys.stdin.read() if path == "-" else open(path, encoding="utf-8").read()
    except OSError as exc:
        print(f"FATAL {ID} NON-FF-CAPTURE {path}: {exc}", file=sys.stderr)
        return 2

    header, rows, bad = None, [], []
    for n, line in enumerate(text.split("\n"), 1):
        if not line.strip():
            continue
        if line.startswith("#"):
            m = HEADER.match(line)
            if m:
                header = m.groupdict()
            continue
        m = ROW.match(line)
        if m:
            rows.append(m.groupdict())
        else:
            bad.append((n, line[:100]))

    def out(code, lines, summary):
        if want_json:
            print(json.dumps({"id": ID, "non_ff": code == 0, "code": code, "summary": summary,
                              "findings": [ln for ln in lines if ln.startswith("FAIL")],
                              "commits": len(rows)}))
        else:
            for ln in lines:
                print(ln)
            if code == 0:
                print(f"PASS: {summary}")
        return code

    if bad:
        lines = [f"FAIL {ID} NON-FF-CAPTURE line {n} is not a capture row: {b!r}" for n, b in bad[:5]]
        return out(2, lines, f"{len(bad)} malformed capture line(s)")
    if header is None:
        return out(2, [f"FAIL {ID} NON-FF-CAPTURE the capture has no header line: without the "
                       f"recorded tip there is nothing to decide"], "no header")
    if header["anc"] == "absent":
        return out(2, [f"FAIL {ID} NON-FF-UNKNOWN recorded tip {header['rec'][:12]} is not in this "
                       f"checkout, so ancestry cannot be decided: a shallow clone fetches the "
                       f"pushed tip only and the tip before the push is absent by construction. "
                       f"This is not a fast-forward that passed and it is not a rewrite - fetch the "
                       f"object, or judge it where it exists"], "the recorded tip is absent")
    if header["new"] == "missing" or header["anc"] == "unknown":
        return out(2, [f"FAIL {ID} NON-FF-UNKNOWN branch {header['branch']} could not be resolved "
                       f"against recorded tip {header['rec'][:12]}: the branch is gone or "
                       f"the tip never existed, so this is not a fast-forward that passed"],
                   "the branch could not be resolved")

    if header["anc"] == "yes":
        return out(0, [], f"{header['branch']} is a fast-forward of "
                          f"{header['rec'][:12]}: {len(rows)} commit(s) added, none removed")

    # ancestor=no: name the divergence, not the culprit.
    added = rows[0]["sha"][:12] if rows else "none"
    return out(1, [
        f"FAIL {ID} NON-FF-DENY {header['branch']} moved from {header['rec'][:12]} to "
        f"{header['new'][:12]} without the recorded tip as an ancestor: commits that were on the "
        f"branch are no longer on it, and the first commit it has that the recorded tip did not "
        f"reach is {added}. A rebase, an amend, a squash and a rewrite all look like this from the "
        f"graph; the row refuses the shape"], "the branch lost commits")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
