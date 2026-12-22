#!/usr/bin/env python3
"""The guest sources' console loop: logcat, dmesg and tombstones off the serial console.

This image has no adbd, so §15.1 sources 2, 3 and 4 cannot be `adb logcat`,
`adb shell dmesg -w` or `adb shell ls -lt /data/tombstones`.  The guest emits
them over the console instead, and this process is the loop that routes them
into their feeds:

    guest console (serial.log)  ->  logcat.feed / dmesg.feed / tombstone.feed

Two things it will not do quietly:

  * it writes its own record line naming the transport it is using
    (`GUEST-FEED transport=console-loop ...`), in `guest-feed.log` and on
    stdout, so a lane's record says how the guest sources were captured;
  * it refuses to call itself ready until a real guest line has been routed
    into each of the three feeds.  `guest-feed.ready` carries the counts.  A
    feed with nothing in it is not "quiet", it is not captured, and the
    supervisor fails the lane on `GUEST-FEED-ABSENT` rather than letting the
    forwarders' heartbeats make an empty source look alive.

usage:
    guestfeed.py --console <serial.log> --out <captures dir> [--ready-wait 120]
"""
import argparse
import json
import os
import re
import sys
import time

DEFAULT_ROUTES = [
    # (source, the pattern that means "this line is that source")
    ("logcat", re.compile(r"\b(logcat|[IVDWEF]/[A-Za-z0-9_.]+ *:|ActivityManager|SurfaceFlinger|"
                          r"logcat-feed|GUEST-LOGCAT)")),
    ("dmesg", re.compile(r"^\[\s*\d+\.\d+\]|\bdmesg\b|\bkernel\b|binder:|lowmemorykiller")),
    ("tombstone-anr", re.compile(r"tombstone|ANR in|am_anr|/data/anr")),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--console", required=True, help="the guest console file the lane writes")
    ap.add_argument("--out", required=True, help="the captures directory holding the feeds")
    ap.add_argument("--ready-wait", type=float, default=120.0,
                    help="how long a guest feed may stay empty before the loop gives up")
    ap.add_argument("--poll", type=float, default=0.5)
    a = ap.parse_args()

    os.makedirs(a.out, exist_ok=True)
    feeds = {src: os.path.join(a.out, f"{src}.feed") for src, _ in DEFAULT_ROUTES}
    for path in feeds.values():
        open(path, "a").close()
    record = os.path.join(a.out, "guest-feed.log")
    ready = os.path.join(a.out, "guest-feed.ready")
    if os.path.exists(ready):
        os.unlink(ready)

    def say(line):
        with open(record, "a") as f:
            f.write(line + "\n")
            f.flush()
            os.fsync(f.fileno())
        print(line, flush=True)

    if not os.path.exists(a.console):
        say(f"GUEST-FEED-FAIL transport=console-loop console={a.console} reason=\"the console file "
            f"does not exist; no guest source can be captured\"")
        return 4
    say(f"GUEST-FEED transport=console-loop console={a.console} pid={os.getpid()} "
        f"sources={','.join(sorted(feeds))} "
        f"note=\"logcat, dmesg and tombstone-anr come off the console: this image has no adbd\"")

    counts = {src: 0 for src in feeds}
    started = time.time()
    pos = 0
    last_ready = 0.0
    while True:
        try:
            with open(a.console, "r", errors="replace") as f:
                f.seek(pos)
                chunk = f.read()
                pos = f.tell()
        except OSError:
            chunk = ""
        for line in chunk.splitlines():
            for src, rx in DEFAULT_ROUTES:
                if rx.search(line):
                    with open(feeds[src], "a") as f:
                        f.write(line + "\n")
                    counts[src] += 1
                    break
        now = time.time()
        if now - last_ready >= 5.0:
            last_ready = now
            with open(ready + ".tmp", "w") as f:
                json.dump({"transport": "console-loop", "console": a.console,
                           "counts": counts, "utc": time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                                                  time.gmtime()),
                           "all_present": all(v > 0 for v in counts.values())},
                          f, indent=2, sort_keys=True)
                f.flush()
                os.fsync(f.fileno())
            os.replace(ready + ".tmp", ready)
            if all(v > 0 for v in counts.values()):
                say("GUEST-FEED-READY transport=console-loop "
                    + " ".join(f"{s}={counts[s]}" for s in sorted(counts)))
                return 0
            if now - started > a.ready_wait:
                missing = [s for s in sorted(counts) if counts[s] == 0]
                say("GUEST-FEED-ABSENT transport=console-loop missing=" + ",".join(missing)
                    + f" waited_s={a.ready_wait:g} reason=\"no guest line reached these feeds; "
                      f"they are not captured, not quiet\"")
                return 5
        time.sleep(a.poll)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(0)
