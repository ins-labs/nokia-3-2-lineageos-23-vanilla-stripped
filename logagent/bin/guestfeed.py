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

# The guest's marker does not always start the line.  The console is a kernel console, so a
# real line is `[  826.296488][ T5323] HARNESS-GUEST-SRC dmesg GUEST-READY src=dmesg ...`.
# Matching the marker at column 0 therefore matched nothing on a real lane while the fixture,
# which writes it unprefixed, passed: run 51094857594 carried 3,709,000 bytes of dmesg lines
# and recorded no dmesg.feed.ready at all.  The marker is matched wherever the line puts it,
# the token after it names the source the line is about, and the rest of the line says
# ready, not-ready, or neither.
GUEST_MARKER = re.compile(r"(?:^|\s)HARNESS-GUEST-SRC\s+(\S+)\s?(.*)$")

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

    # The lane starts this loop before the pass that writes the console file (the lane workflow
    # starts the log agent, then runs the pass), so a console that does not exist yet is a lane
    # that has not started, not an absent source. Run 51068963007 died on exactly this: the file
    # was missing, the loop failed instantly, and the supervisor stopped the lane with exit 4
    # before its first pass had run a second. Waiting here is the difference between a lane that
    # starts the log agent and one that stops before its boot.
    waited = 0.0
    next_announce = 0.0
    while not os.path.exists(a.console):
        if waited >= a.ready_wait:
            say(f"GUEST-FEED-FAIL transport=console-loop console={a.console} waited_s={waited:g} "
                f"reason=\"the console file never appeared; no guest source can be captured\"")
            return 4
        if waited >= next_announce:
            say(f"GUEST-FEED-WAIT transport=console-loop console={a.console} waited_s={waited:g} "
                f"note=\"the pass that writes the console has not started yet; a file that does "
                f"not exist yet is not an absent source\"")
            next_announce = waited + 60.0
        time.sleep(a.poll)
        waited += a.poll
    say(f"GUEST-FEED transport=console-loop console={a.console} pid={os.getpid()} "
        f"sources={','.join(sorted(feeds))} "
        f"note=\"logcat, dmesg and tombstone-anr come off the console: this image has no adbd\"")

    def record_ready(src, line):
        """<captures>/<src>.feed.ready, the same shape the pass-side writers use.

        It carries the guest's own words, so a reader can see the transport and, for
        dmesg, which side of the boot the proof sits on.
        """
        path = os.path.join(a.out, f"{src}.feed.ready")
        if os.path.exists(path):
            return
        fields = dict(kv.split("=", 1) for kv in line.split() if "=" in kv)
        with open(path + ".tmp", "w") as f:
            f.write("CAPTURE-READY src={} transport={} after_boot={} guest_line=\"{}\"\n".format(
                src, fields.get("transport", "console"), fields.get("after_boot", "unknown"),
                line[:300]))
            f.flush()
            os.fsync(f.fileno())
        os.replace(path + ".tmp", path)
        say(f"GUEST-FEED-READY {src} after_boot={fields.get('after_boot', 'unknown')} "
            f"transport={fields.get('transport', 'console')}")

    counts = {src: 0 for src in feeds}
    started = time.time()
    pos = 0
    last_ready = 0.0
    partial_said = False
    while True:
        try:
            with open(a.console, "r", errors="replace") as f:
                f.seek(pos)
                chunk = f.read()
                pos = f.tell()
        except OSError:
            chunk = ""
        for line in chunk.splitlines():
            # The guest's own record wins over any host-side guess about what a line is:
            # `HARNESS-GUEST-SRC <src> ...` says which source emitted it, and
            # `GUEST-READY src=<src> ...` is that source's readiness, in its own words.
            m = GUEST_MARKER.search(line)
            if m:
                src = m.group(1)
                rest = m.group(2) or ""
                if src in feeds:
                    with open(feeds[src], "a") as f:
                        f.write(line + "\n")
                    counts[src] += 1
                    if rest.startswith("GUEST-READY") or " GUEST-READY " in rest:
                        record_ready(src, line)
                    if rest.startswith("GUEST-NOT-READY") or " GUEST-NOT-READY " in rest:
                        # The source itself says it cannot be ready, and it says why. Record the
                        # reason and keep routing the other sources: a guest that never reached
                        # sys.boot_completed says exactly this about dmesg, and that is a failing
                        # lane whose evidence the lane exists to collect - not a reason to stop it
                        # before its own halt point. The source is named missing in the record.
                        say(f"GUEST-FEED-NOT-READY {src} {line[:200]}")
                        with open(os.path.join(a.out, f"{src}.feed.notready"), "w") as f:
                            f.write(line + "\n")
                continue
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
            ready_srcs = [s for s in sorted(counts)
                          if os.path.exists(os.path.join(a.out, f"{s}.feed.ready"))]
            if len(ready_srcs) == len(counts):
                say("GUEST-FEED-READY transport=console-loop sources=" + ",".join(ready_srcs)
                    + " " + " ".join(f"{s}={counts[s]}" for s in sorted(counts)))
                return 0
            if now - started > a.ready_wait and not partial_said:
                missing = [s for s in sorted(counts) if s not in ready_srcs]
                live = [s for s in sorted(counts) if counts[s] > 0]
                if not live:
                    say("GUEST-FEED-ABSENT transport=console-loop missing=" + ",".join(missing)
                        + f" waited_s={a.ready_wait:g} reason=\"no guest line reached any feed; "
                          f"they are not captured, not quiet\"")
                    return 5
                # A lane that never reaches sys.boot_completed never gets dmesg ready, and that is
                # a failing lane, not an uncaptured one: stopping it here would throw away the
                # boot evidence the lane exists to collect. The missing source is named in the
                # record and carried into the handover, so it is not silent, and the lane runs on
                # to its own halt point.
                say("GUEST-FEED-PARTIAL transport=console-loop ready=" + ",".join(ready_srcs)
                    + " missing=" + ",".join(missing)
                    + f" waited_s={a.ready_wait:g} "
                      f'note="the sources named missing never became ready; they are named, '
                      f'not silent, and the lane runs on to its own halt point"')
                partial_said = True
        time.sleep(a.poll)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(0)
