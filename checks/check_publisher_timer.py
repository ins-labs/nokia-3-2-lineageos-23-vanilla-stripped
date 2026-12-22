#!/usr/bin/env python3
"""CHK-PUBLISHER-OWN-TIMER: the live-log publisher ran on its own timer, not inside the waits.

Plan row C19 (`moos-labs/gsi-boot-review`, RULES.md at 9fd93ef7):

  "Live-log publisher runs on its own timer, independent of boot waits; publishing must not stop
   across flash/reboot into the image"

The plan names a rule and no artefact. What the rule is about is the publisher's own record:
`$out/live-push.log`, which `scripts/push-feed.sh` appends one line to per push attempt, and
`$out/milestones.txt`, which the pass appends to as it moves. `checks/capture_publish_series.sh`
merges them into one series; this check reads that series and never touches the lane itself, so
the same capture decides the same way after the run is gone.

    <utc> PUBLISH console=<n> logcat=<n> host=<n>    a publication that landed
    <utc> MISS HARNESS-LIVELOG-FAILED               a push that did not land
    <utc> MILESTONE flashed_image                   what the pass was doing at that moment

What it decides: the publisher is a timer if its own series has no hole. Two publications more
than `--max-gap` seconds apart mean the publisher was not running on its own cadence in between -
whatever the reason, and the reason is the pass's, not the publisher's. That is the whole rule,
and it is deliberately about the series rather than about the code: a publisher driven from inside
a boot wait publishes right up to the flash, nothing at all across it, and everything afterwards
in one burst, which is exactly a hole.

  - **PUBLISH-EMPTY** (exit 2): no publication at all. Nothing to judge.
  - **PUBLISH-ONCE** (exit 2): one publication. A publisher that ran once is not a timer.
  - **PUBLISH-STOPPED** (exit 1): a hole wider than `--max-gap`. The finding names both ends, the
    width, and up to three milestones or failed pushes that fall inside it, so a reader is told
    which wait the publisher was silent across instead of having to line up two files.
  - **CAPTURE-MALFORMED** (exit 2): a row that is not `<utc> <KIND> [detail]`, an unknown KIND, or
    a time that does not parse. A capture that skips what it does not understand reports on a log
    it did not read.

A failed push is NOT a publication and does not close a hole: the feed did not advance, so a
reader had nothing new to read. It is reported inside the finding, because a publisher that tried
and failed is a different repair from a publisher that was not running.

What it does not prove: that the published bytes are current, that the feed is append-only, or
that the pass was healthy. Those are C2 (`tip-advance`) and the stream gate. This check decides
one thing - whether the publisher has a cadence of its own.

Exit: 0 every publication within `--max-gap` of the next, 1 a hole, 2 nothing to judge or a
capture that cannot be read.
"""
import json
import re
import sys
from datetime import datetime, timezone

ID = "CHK-PUBLISHER-OWN-TIMER"
MAX_GAP_S = 60.0
STAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
KINDS = ("PUBLISH", "MISS", "MILESTONE")


def parse_time(text):
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def read_series(text):
    rows, malformed = [], []
    for n, line in enumerate(text.split("\n"), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        parts = line.split()
        if len(parts) < 2 or not STAMP.match(parts[0]) or parts[1] not in KINDS:
            malformed.append((n, line.strip()[:120]))
            continue
        try:
            rows.append({"n": n, "at": parse_time(parts[0]), "kind": parts[1],
                         "detail": " ".join(parts[2:])})
        except ValueError:
            malformed.append((n, line.strip()[:120]))
    rows.sort(key=lambda r: (r["at"], r["n"]))
    return rows, malformed


def main(argv):
    path = None
    max_gap = MAX_GAP_S
    want_json = False
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ("-h", "--help"):
            print(__doc__)
            return 0
        if a == "--json":
            want_json = True
        elif a == "--max-gap":
            i += 1
            if i >= len(argv):
                print(f"FATAL {ID} PUBLISHER-ARGS --max-gap needs a value", file=sys.stderr)
                return 2
            try:
                max_gap = float(argv[i])
            except ValueError:
                print(f"FATAL {ID} PUBLISHER-ARGS --max-gap {argv[i]!r} is not a number",
                      file=sys.stderr)
                return 2
        elif a.startswith("-"):
            print(f"FATAL {ID} PUBLISHER-ARGS unknown argument {a!r}", file=sys.stderr)
            return 2
        elif path is None:
            path = a
        else:
            print(f"FATAL {ID} PUBLISHER-ARGS more than one capture given", file=sys.stderr)
            return 2
        i += 1

    if path is None:
        print(f"FATAL {ID} PUBLISHER-ARGS no capture given: pipe the capture in or name a file",
              file=sys.stderr)
        return 2
    if max_gap <= 0:
        print(f"FATAL {ID} PUBLISHER-ARGS --max-gap must be positive", file=sys.stderr)
        return 2

    try:
        if path == "-":
            text = sys.stdin.read()
        else:
            with open(path, "r", encoding="utf-8", errors="replace") as fh:
                text = fh.read()
    except OSError as exc:
        print(f"FATAL {ID} PUBLISHER-CAPTURE-MISSING {path}: {exc}", file=sys.stderr)
        return 2

    rows, malformed = read_series(text)
    publishes = [r for r in rows if r["kind"] == "PUBLISH"]

    def finish(code, lines, summary):
        if want_json:
            print(json.dumps({"id": ID, "publisher_timer": code == 0, "code": code,
                              "summary": summary,
                              "findings": [ln for ln in lines if ln.startswith("FAIL")],
                              "publishes": len(publishes)}))
        else:
            for ln in lines:
                print(ln)
            if code == 0:
                print(f"PASS: {summary}")
        return code

    if malformed:
        lines = [f"FAIL {ID} CAPTURE-MALFORMED line {n} is not a series row: {body!r}"
                 for n, body in malformed[:5]]
        if len(malformed) > 5:
            lines.append(f"FAIL {ID} CAPTURE-MALFORMED ... and {len(malformed) - 5} more")
        return finish(2, lines, f"{len(malformed)} malformed capture line(s)")

    if not publishes:
        return finish(2, [f"FAIL {ID} PUBLISH-EMPTY the series holds no publication: the publisher "
                          f"left no record of itself, so its cadence cannot be judged"],
                      "no publication in the capture")

    if len(publishes) == 1:
        return finish(2, [f"FAIL {ID} PUBLISH-ONCE the series holds one publication, at "
                          f"{publishes[0]['at']:%Y-%m-%dT%H:%M:%SZ}: one push is not a cadence"],
                      "one publication only")

    span = (publishes[-1]["at"] - publishes[0]["at"]).total_seconds()
    findings, worst = [], 0.0
    for prev, nxt in zip(publishes, publishes[1:]):
        gap = (nxt["at"] - prev["at"]).total_seconds()
        worst = max(worst, gap)
        if gap <= max_gap:
            continue
        inside = [r for r in rows
                  if r["kind"] != "PUBLISH" and prev["at"] < r["at"] < nxt["at"]]
        marks = [r for r in inside if r["kind"] == "MILESTONE"]
        misses = [r for r in inside if r["kind"] == "MISS"]
        # A failed push is named separately and never cut off by the milestone cap: "the loop was
        # not running" and "the loop ran and its push was refused" are different repairs, and a
        # reader deciding which one is looking at them cannot be told only the first.
        named = ", ".join(f"{r['detail']} at {r['at']:%H:%M:%SZ}" for r in marks[:3])
        if len(marks) > 3:
            named += f", and {len(marks) - 3} more milestone(s)"
        failed = ", ".join(f"{r['at']:%H:%M:%SZ} ({r['detail']})" for r in misses[:2])
        if len(misses) > 2:
            failed += f", and {len(misses) - 2} more"
        detail = ""
        if named:
            detail += f"; the pass recorded {named} inside that hole"
        if failed:
            detail += (f"; the publisher's push failed at {failed}, so the loop was running and "
                       f"the feed was not advancing")
        if not named and not failed:
            detail += ("; the pass recorded nothing inside it either, so the publisher was simply "
                       "not running")
        findings.append(
            f"FAIL {ID} PUBLISH-STOPPED nothing was published between "
            f"{prev['at']:%Y-%m-%dT%H:%M:%SZ} and {nxt['at']:%Y-%m-%dT%H:%M:%SZ}, "
            f"{gap:.0f}s at a {max_gap:g}s bound" + detail)

    summary = (f"{len(publishes)} publication(s) over {span:.0f}s, widest hole {worst:.0f}s "
               f"against a {max_gap:g}s bound")
    if findings:
        return finish(1, findings, summary)
    return finish(0, [], summary)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
