#!/usr/bin/env python3
"""Per-party receive-pack endpoint.

The party is bound by the remote the pusher is configured with, not by any
commit metadata: this endpoint sets PARTY in the environment of the
receive-pack it execs, and the pre-receive hook decides what that party may
write.  A party that pushes another party's ref is refused on the channel,
before any author is looked at (there is no author check left in per-party
mode).

In deployment each endpoint is a separate credential (a deploy key whose
ref rule is the same set).  Locally the binding is the remote configuration.
"""
import os
import sys

if len(sys.argv) < 3:
    sys.exit("usage: refgate.py <party> <repo>")
party, repo = sys.argv[1], sys.argv[2]
os.environ["PARTY"] = party
os.execvp("git", ["git", "receive-pack", repo])
