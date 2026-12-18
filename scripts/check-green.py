#!/usr/bin/env python3
"""Exit non-zero unless both passes are green.

A test that failed on either image blocks publication. A test that came out partial (the
framework was there but the surface it needs is not, audio without a player app for
example) blocks publication only when the candidate is worse than the control: an
identical partial on both images is a limit of the emulated environment, is listed as
such in the notes, and is not a regression caused by the strip.
"""
import json
import sys

if len(sys.argv) != 3:
    print("usage: check-green.py control.json candidate.json")
    sys.exit(2)

control = json.load(open(sys.argv[1]))
candidate = json.load(open(sys.argv[2]))
problems = []

for label, data in (("control", control), ("candidate", candidate)):
    if data.get("failed"):
        problems.append("%s failed: %s" % (label, ", ".join(data["failed"])))
    print("%-10s passed=%s failed=%s partial=%s"
          % (label, data.get("passed"), data.get("failed"), data.get("partial")))

worse = sorted(set(candidate.get("partial", [])) - set(control.get("partial", [])))
if worse:
    problems.append("candidate is worse than control on: %s" % ", ".join(worse))

shared = sorted(set(candidate.get("partial", [])) & set(control.get("partial", [])))
if shared:
    print("partial on both images (a limit of the VM, not of the strip): %s" % ", ".join(shared))

if problems:
    print("\n".join(problems))
    sys.exit(1)
print("both passes are green")
