#!/usr/bin/env python3
"""Read every line of a lane's log as it arrives and report what changed, once a minute.

Not a filter: every line is counted, including lines whose shape has never been seen before,
because an unknown message type is usually the interesting one. Each minute it emits one
digest line - top tags by volume, tags new this minute, tags that have gone silent, the
current clock and the last line - into the same milestones file the lanes already publish,
so the digest reaches Loki with everything else.

Never blocks the lane: it only reads the file the lane is writing, keeps counters in memory
and appends one line a minute.

usage: log-reader.py <outdir> <variant> <logfile>
"""
import collections
import json
import os
import re
import sys
import time

OUT = sys.argv[1]
VARIANT = sys.argv[2]
LOGFILE = sys.argv[3]
DIGEST_EVERY = int(os.environ.get("DIGEST_EVERY", "60"))
MAX_TAGS = 5000

KERNEL_TS = re.compile(r"^\[\s*(\d+\.\d+)\]\s*(\[[^\]]*\])?\s*")
HEX = re.compile(r"0x[0-9a-fA-F]+")
NUM = re.compile(r"\b\d+\b")


def tag_of(line):
    """A stable key for the message type, so repeats of the same message collapse."""
    raw = line
    m = KERNEL_TS.match(raw)
    if m:
        raw = raw[m.end():]
    raw = HEX.sub("0x#", raw)
    raw = NUM.sub("#", raw)
    if ":" in raw:
        head = raw.split(":", 1)[0]
        head = head.strip()
        if 0 < len(head) <= 48:
            return head
    words = raw.split()
    return " ".join(words[:4])[:48] if words else "(blank)"


def clock_of(line):
    m = KERNEL_TS.match(line)
    if m:
        return "guest t=%ss" % m.group(1)
    m = re.match(r"^(\d{4}-\d{2}-\d{2}T[\d:.]+Z)", line)
    if m:
        return m.group(1)
    return ""


def append_milestone(text):
    path = os.path.join(OUT, "milestones.txt")
    try:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write("%s %s\n" % (time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), text))
    except OSError:
        pass


def main():
    os.makedirs(OUT, exist_ok=True)
    seen_tags = {}            # tag -> first time seen (run-wide)
    last_seen = {}            # tag -> last time seen
    minute_counts = collections.Counter()
    total = 0
    last_line = ""
    last_clock = ""
    pos = 0
    window_start = time.time()
    idle_cycles = 0

    while not os.path.exists(os.path.join(OUT, "live-state", "stop-reader")):
        chunk = b""
        try:
            size = os.path.getsize(LOGFILE)
            if size < pos:  # truncated or rotated
                pos = 0
            if size > pos:
                with open(LOGFILE, "rb") as fh:
                    fh.seek(pos)
                    chunk = fh.read(min(size - pos, 4 << 20))
                    pos = fh.tell()
        except OSError:
            idle_cycles += 1
        now = time.time()
        if chunk:
            for raw in chunk.decode("utf-8", "replace").splitlines():
                if not raw.strip():
                    continue
                total += 1
                t = tag_of(raw)
                if t not in seen_tags:
                    seen_tags[t] = now
                    if len(seen_tags) > MAX_TAGS:
                        # keep memory bounded, never drop the line's count
                        oldest = min(seen_tags, key=seen_tags.get)
                        seen_tags.pop(oldest, None)
                last_seen[t] = now
                minute_counts[t] += 1
                last_line = raw[:300]
                c = clock_of(raw)
                if c:
                    last_clock = c
        if now - window_start >= DIGEST_EVERY:
            window = now - window_start
            new_this = [t for t, first in seen_tags.items() if now - first <= window]
            steady_before = [t for t, last in last_seen.items() if (now - last) > window and (now - last) <= 3 * window]
            top = ", ".join("%s:%d" % (t, n) for t, n in minute_counts.most_common(5))
            digest = (
                "digest %s: %d lines in %ds, top [%s], new [%s], silent [%s], clock %s, last \"%s\""
                % (
                    VARIANT,
                    sum(minute_counts.values()),
                    int(window),
                    top or "-",
                    ", ".join(sorted(new_this)[:6]) or "-",
                    ", ".join(sorted(steady_before)[:6]) or "-",
                    last_clock or "-",
                    last_line[:140],
                )
            )
            append_milestone(digest)
            try:
                with open(os.path.join(OUT, "digest.jsonl"), "a", encoding="utf-8") as fh:
                    fh.write(json.dumps({
                        "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                        "variant": VARIANT,
                        "lines": sum(minute_counts.values()),
                        "total_lines": total,
                        "top": minute_counts.most_common(20),
                        "new": sorted(new_this),
                        "silent": sorted(steady_before),
                        "clock": last_clock,
                        "last": last_line,
                    }) + "\n")
            except OSError:
                pass
            minute_counts.clear()
            window_start = now
        time.sleep(1)


if __name__ == "__main__":
    main()
