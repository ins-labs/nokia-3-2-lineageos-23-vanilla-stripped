#!/usr/bin/env python3
"""CHK-TIP-ADVANCE: the feed branch advanced on time, published what it appended, and only grew.

Plan row C2 (`moos-labs/gsi-boot-review`, RULES.md at 45a62d4):

  "Push every 60 s or 64 KiB, flush+fsync before commit, exact snapshot | check: `tip-advance`"

The plan names a check and no artefact. The history the rule is about is the run's own feed branch,
`run-logs/<run_id>`, which `scripts/live-log.sh` commits and pushes on an interval and then fetches
back to verify. `checks/capture_tips.sh` turns that branch into one line per commit; this check
reads the lines. It never talks to git itself, so the same capture decides the same way on any
machine and after the run is gone.

The capture, one row per commit in the branch's own order:

    # tip-advance capture: branch=run-logs/<run> path=logs/<run>-<variant>.log
    # columns: sha parent ct size blob_sha256 prefix_sha256
    # tip: <sha>
    <sha> <parent> <committer epoch> <blob bytes> <sha256 of the blob> <sha256 of its first min(size, prev size) bytes>

What it decides, and how each decision reads C2:

  - **Every 60 s, or as soon as 64 KiB.** C2 gives the feed two bounds, and either one being due
    obliges a push: 60 s after the last one, or the moment 64 KiB has accumulated. So a gap over
    60 s is excused only when there was nothing to publish (a quiet feed). Two refusals follow:
    `TIP-GAP-LATE` when a gap over 60 s published between 1 byte and 64 KiB (the clock bound
    expired with bytes pending), and `TIP-GAP-TOO-LONG` when it published 64 KiB or more (the size
    bound itself came due inside the gap, so the feed was silent while it had a push owed). The
    second is the case that matters in practice. The earlier reading of this clause excused a feed
    that went quiet and then published megabytes in one go, which is what a publisher driven from
    inside a boot wait does across a flash and reboot: lane-6's own reboot gap is the measured shape
    (175 s with nothing published, 10:12:20Z to 10:15:15Z), and lane-7's is 166 s across the same
    window. An earlier draft of this comment cited twelve minutes of silence on lane-7; that number
    came from a cached read of the feed and never happened.
  - **Append-only.** Every row's size must be at least the previous row's, and the sha256 of its
    first `min(size, prev size)` bytes must equal the previous row's blob sha256. That is the
    append-only property decided on content rather than asserted: a rewritten or truncated log
    fails even when its size grew. `TIP-NOT-APPEND-ONLY`.
  - **One line.** Every row's parent must be the row before it, and no commit may appear twice. A
    merge, a rebase or a second root on the feed branch means the published log is not one stream
    of appends. `TIP-CHAIN-BROKEN`. This does not prove no force-push ever happened - see below.

Codes:

  TIP-GAP-LATE          a gap over 60 s that published between 1 byte and 64 KiB
  TIP-GAP-TOO-LONG      a gap over 60 s that published 64 KiB or more: the size bound came due
                        inside the gap and the feed stayed silent
  TIP-CLOCK-BACKWARDS   a row's committer time is before the row above it
  TIP-NOT-APPEND-ONLY   a row's size shrank, or its prefix is not the previous blob
  TIP-CHAIN-BROKEN      a row's parent is not the row above it, or a commit appears twice
  TIP-CAPTURE-MISSING   the capture file is absent (exit 2)
  TIP-CAPTURE-UNPARSEABLE  a row is not six tab-separated fields, or a number does not parse (exit 2)
  TIP-CAPTURE-EMPTY     the capture holds no commit row (exit 2)
  TIP-CAPTURE-STALE     the header's tip is not the last row (exit 2): the capture is a partial read

What this check cannot decide, stated rather than papered over:

  - **When the bytes were written.** The capture sees when they were *published*. A quiet gap (no
    bytes published because none were committed) is reported as a note and not refused, because the
    alternative is failing a lane whose guest simply stopped writing. The cost of that reading is
    that a producer that wrote 1 KiB at the start of a quiet minute and published it at the end of
    it is indistinguishable from one that wrote it at the end - the capture cannot see the write.
  - **Flush and fsync before the commit.** `live-log.sh` appends and commits; whether the bytes
    reached the disk before the commit is a property of that script's own calls, not of the
    history. What the history shows is the consequence the rule cares about: the published snapshot
    is the file, and it only ever grows.
  - **A force-push.** A rewrite that leaves a linear chain of appends behind it is invisible here.
    Detecting it needs a tip recorded over time while the lane runs; that record does not exist
    yet, and C3's tampering half is blocked on it (reported, not worked around).

Usage:
  checks/check_tip_advance.py <capture.tsv> [--gap-s 60] [--chunk-bytes 65536] [--json]

Exit 0 when every push was on time or on size, every row only grew, and the chain is one line; 1
with one `FATAL CHK-TIP-ADVANCE <CODE> ...` line per break; 2 when the check cannot run.
"""
import argparse
import json
import re
import sys
from pathlib import Path

ID = "CHK-TIP-ADVANCE"

GAP_MAX_S = 60.0
CHUNK_BYTES = 65536


class Findings:
    def __init__(self):
        self.items = []
        self.notes = []

    def add(self, code, detail):
        self.items.append((code, detail))

    def note(self, line):
        self.notes.append(line)


def load(path, findings):
    """(header dict, rows). Rows are dicts; None when the capture cannot be read at all."""
    header = {}
    rows = []
    for n, raw in enumerate(path.read_text(encoding="utf-8", errors="replace").split("\n"), 1):
        line = raw.rstrip("\n")
        if not line.strip():
            continue
        if line.startswith("#"):
            body = line.lstrip("#").strip()
            match = re.match(r"^([A-Za-z][A-Za-z-]*):\s*(.*)$", body)
            if match:
                header[match.group(1)] = match.group(2).strip()
            for part in body.split():
                if "=" in part:
                    key, value = part.split("=", 1)
                    header[key.strip()] = value.strip()
            continue
        fields = line.split("\t")
        if len(fields) != 6:
            findings.add("TIP-CAPTURE-UNPARSEABLE",
                         f"capture:{n} has {len(fields)} tab-separated fields, not 6 "
                         f"(sha, parent, ct, size, blob_sha256, prefix_sha256): {line[:100]!r}")
            return None, None
        sha, parent, ct, size, blob_sha, prefix_sha = (f.strip() for f in fields)
        try:
            row = {"sha": sha, "parent": parent, "ct": int(ct), "size": int(size),
                   "blob_sha256": blob_sha, "prefix_sha256": prefix_sha, "line": n}
        except ValueError:
            findings.add("TIP-CAPTURE-UNPARSEABLE",
                         f"capture:{n} has a committer time or a size that is not an integer: "
                         f"{line[:100]!r}")
            return None, None
        rows.append(row)
    if not rows:
        findings.add("TIP-CAPTURE-EMPTY",
                     f"{path} holds no commit row: an empty capture is not a lane that pushed "
                     f"nothing, it is a capture that read nothing")
        return header, None
    return header, rows


def check_chain(rows, findings):
    seen = {}
    for i, row in enumerate(rows):
        if row["sha"] in seen:
            findings.add("TIP-CHAIN-BROKEN",
                         f"capture:{row['line']} repeats commit {row['sha'][:12]} (first at "
                         f"capture:{seen[row['sha']]}): one commit cannot appear twice in a chain")
        seen[row["sha"]] = row["line"]
        if i == 0:
            continue
        prev = rows[i - 1]
        if row["parent"] != prev["sha"]:
            findings.add("TIP-CHAIN-BROKEN",
                         f"capture:{row['line']} has parent {row['parent'][:12]}, and the row above "
                         f"it is {prev['sha'][:12]}: the feed branch is not one line of commits "
                         f"(a merge, a rebase or a second root), so the published log is not one "
                         f"stream of appends")


def check_pace(rows, gap_max, chunk, findings, stats):
    for i in range(1, len(rows)):
        prev, row = rows[i - 1], rows[i]
        gap = row["ct"] - prev["ct"]
        delta = row["size"] - prev["size"]
        stats["max_gap"] = max(stats["max_gap"], gap)
        stats["max_delta"] = max(stats["max_delta"], delta)
        if gap < 0:
            findings.add("TIP-CLOCK-BACKWARDS",
                         f"capture:{row['line']} is {abs(gap)}s before the row above it: the "
                         f"branch's own committer times do not move forward, so no gap in this "
                         f"capture can be read as a delay")
            continue
        if gap <= gap_max:
            stats["on_time"] += 1
            continue
        if delta == 0:
            stats["quiet"] += 1
            findings.note(f"NOTE {ID} capture:{row['line']} follows a {gap:g}s gap and published "
                          f"nothing: no bytes were committed in that gap, so no push was due. The "
                          f"capture cannot see when bytes were written, only when they were "
                          f"published")
            continue
        if delta >= chunk:
            findings.add("TIP-GAP-TOO-LONG",
                         f"capture:{row['line']} published {delta} bytes {gap:g}s after the push "
                         f"before it: C2's size bound came due as soon as {chunk} bytes had "
                         f"accumulated, which was inside this gap, so the feed was silent while it "
                         f"had a push owed. A quiet feed is excused by publishing nothing; a busy "
                         f"one is not")
            continue
        findings.add("TIP-GAP-LATE",
                     f"capture:{row['line']} published {delta} bytes {gap:g}s after the push "
                     f"before it: C2 gives a push 60 s or 64 KiB, and this one took {gap:g}s to "
                     f"publish less than the size bound. Those bytes sat unpublished past the clock")


def check_append(rows, findings):
    for i in range(1, len(rows)):
        prev, row = rows[i - 1], rows[i]
        if row["size"] < prev["size"]:
            findings.add("TIP-NOT-APPEND-ONLY",
                         f"capture:{row['line']} is {row['size']} bytes and the row above it is "
                         f"{prev['size']}: the published log shrank, so it was rewritten rather "
                         f"than appended to")
            continue
        if row["prefix_sha256"] != prev["blob_sha256"]:
            findings.add("TIP-NOT-APPEND-ONLY",
                         f"capture:{row['line']} keeps {prev['size']} bytes of the previous "
                         f"snapshot with sha256 {row['prefix_sha256'][:12]}, and the previous "
                         f"snapshot's own sha256 is {prev['blob_sha256'][:12]}: the bytes before "
                         f"the old end changed, so this push is not an append")


def main(argv):
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("capture", nargs="?")
    ap.add_argument("--gap-s", type=float, default=GAP_MAX_S)
    ap.add_argument("--chunk-bytes", type=int, default=CHUNK_BYTES)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("-h", "--help", action="store_true")
    args, unknown = ap.parse_known_args(argv)
    if args.help:
        print(__doc__)
        return 0
    if unknown:
        print(f"FATAL {ID} TIP-ARGS unknown argument(s): {' '.join(unknown)}", file=sys.stderr)
        return 2
    if not args.capture:
        print(f"FATAL {ID} TIP-ARGS no capture file given", file=sys.stderr)
        return 2
    path = Path(args.capture).resolve()
    if not path.is_file():
        print(f"FATAL {ID} TIP-CAPTURE-MISSING {path} is not a file: C2 cannot be decided without "
              f"the feed branch's own commit log", file=sys.stderr)
        return 2
    if args.gap_s <= 0 or args.chunk_bytes <= 0:
        print(f"FATAL {ID} TIP-ARGS --gap-s and --chunk-bytes must be positive", file=sys.stderr)
        return 2

    findings = Findings()
    header, rows = load(path, findings)
    if rows is None:
        for code, detail in findings.items:
            print(f"FATAL {ID} {code} {detail}", file=sys.stderr)
        return 2
    tip = header.get("tip")
    if tip and rows[-1]["sha"] != tip:
        print(f"FATAL {ID} TIP-CAPTURE-STALE the capture names tip {tip[:12]} and its last row is "
              f"{rows[-1]['sha'][:12]}: a partial read of the branch cannot say what came after it",
              file=sys.stderr)
        return 2

    stats = {"max_gap": 0, "max_delta": 0, "on_time": 0, "on_size": 0, "quiet": 0}
    check_chain(rows, findings)
    check_pace(rows, args.gap_s, args.chunk_bytes, findings, stats)
    check_append(rows, findings)

    span = rows[-1]["ct"] - rows[0]["ct"]
    print(f"branch:   {header.get('branch', '(unnamed)')} path {header.get('path', '(unnamed)')}")
    print(f"commits:  {len(rows)}, {span}s of committer time, {rows[-1]['size']} bytes at the tip")
    print(f"pace:     {stats['on_time']} pair(s) within {args.gap_s:g}s, "
          f"{stats['on_size']} within {args.chunk_bytes} bytes, {stats['quiet']} quiet gap(s); "
          f"longest gap {stats['max_gap']}s, largest push {stats['max_delta']} bytes")
    findings.note(f"NOTE {ID} the capture is the branch's own history, read by "
                  f"checks/capture_tips.sh: this check decides when bytes were published and that "
                  f"the file only grew, not when they were written, and it cannot see a force-push "
                  f"that left a linear chain behind it")
    for line in findings.notes:
        print(line)
    if args.json:
        print(json.dumps({"id": ID, "tip_advance": not findings.items, "commits": len(rows),
                          "stats": stats,
                          "findings": [{"code": c, "detail": d} for c, d in findings.items],
                          "notes": findings.notes}, indent=2))
    if findings.items:
        sys.stdout.flush()
        for code, detail in findings.items:
            print(f"FATAL {ID} {code} {detail}", file=sys.stderr)
        named = ", ".join(sorted({c for c, _ in findings.items}))
        print(f"{ID}: the feed branch did not advance as C2 asks ({named})", file=sys.stderr)
        return 1
    if not args.json:
        print(f"PASS {ID} {len(rows)} pushes, every one on time or on size, every one an append, "
              f"one line of commits, at {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
