#!/usr/bin/env python3
"""The live feed's bookkeeping line cannot fail the pass when a feed file is missing.

Why this exists: the live feed pushes the console, the logcat and the host log to a run-logs
branch and then records the pushed sizes. That record used `wc -c < file`, and a redirect from a
file that is not there fails the command, so the echo fails, so the feed dies. The hard stream gate
then reads a dead feed as "a guest stream ended mid-attempt" and fails the pass. It has happened
twice:

  run 50720098259 at 03:35:11Z - `lib.sh: line 768: .../logs/50720098259-control-logcat.log: No such
  file or directory`
  run 50823068070 at 14:49:35Z - `lib.sh: line 819: .../logs/50823068070-control-logcat.log: No such
  file or directory`, then `HARNESS-STREAM-HARDSTOP guest stream ended ... the attempt is stopped
  because it has no complete guest log`, pass-control.rc=1, guest healthy at boot_completed=1
  uptime=337.

The fix that followed the first death re-created the directories on every call. That covered the
write and left the read, so the second death was the same line and the same message. feed_size()
reads the size without a redirect and returns 0 when the file is absent.
"""
import os, pathlib, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
LIB = ROOT / "scripts" / "lib.sh"
# C4 moved the push and its bookkeeping line out of lib.sh into push-feed.sh; the line the
# assertions below are about lives there now, and the publisher calls it.
FEED = ROOT / "scripts" / "push-feed.sh"


def extract_function(text, name):
    start = text.index(f"{name}() {{")
    end = text.index("\n  }\n", start) + 4
    return text[start:end]


def run_size(path):
    tmp = pathlib.Path(tempfile.mkdtemp())
    (tmp / "func.sh").write_text(extract_function(LIB.read_text(), "feed_size"))
    out = subprocess.run(["sh", "-c", '. "$1"; feed_size "$2"', "sh", str(tmp / "func.sh"), str(path)],
                         capture_output=True, text=True)
    return out.returncode, out.stdout.strip(), out.stderr.strip()


def main():
    text = LIB.read_text()
    fails = 0

    def check(name, ok, detail=""):
        nonlocal fails
        print(("PASS " if ok else "FAIL ") + name + (f": {detail}" if detail else ""))
        if not ok:
            fails += 1

    tmp = pathlib.Path(tempfile.mkdtemp())
    missing = tmp / "logs" / "50823068070-control-logcat.log"
    rc, out, err = run_size(missing)
    check("absent feed file: the size read succeeds", rc == 0, f"rc={rc} err={err[:120]}")
    check("absent feed file: it prints 0", out == "0", f"out={out!r}")

    empty = tmp / "empty.log"
    empty.write_text("")
    rc, out, _ = run_size(empty)
    check("empty feed file: prints 0", rc == 0 and out == "0", f"rc={rc} out={out!r}")

    sized = tmp / "sized.log"
    sized.write_text("x" * 1234)
    rc, out, _ = run_size(sized)
    check("existing feed file: prints its byte count", rc == 0 and out == "1234", f"rc={rc} out={out!r}")

    noperm = tmp / "noperm.log"
    noperm.write_text("x")
    os.chmod(noperm, 0o000)
    rc, out, _ = run_size(noperm)
    check("unreadable feed file: still succeeds and prints a number",
          rc == 0 and out.isdigit(), f"rc={rc} out={out!r}")

    # C4 moved the push out of lib.sh into scripts/push-feed.sh; the line this test has always
    # been about is there, and it still appends to live-push.log. The three sizes are now read
    # where they are known, in live_publish, and handed in - so both halves are checked: the line
    # takes its sizes from the caller, and the caller reads all three through feed_size.
    book = [l for l in FEED.read_text().splitlines()
            if "pushed %s" in l and '>> "$out/live-push.log"' in l]
    check("there is exactly one bookkeeping line, and it appends to live-push.log", len(book) == 1, str(book))
    line = book[0] if book else ""
    check("the bookkeeping line no longer uses a redirect to read a size", "wc -c <" not in line, line[:120])
    check("the bookkeeping line takes its sizes from the caller", '"$detail"' in line, line[:160])
    caller, collecting = [], False
    for raw in LIB.read_text().splitlines():
        if 'push_feed "' in raw:
            collecting = True
        if collecting:
            caller.append(raw.rstrip("\\"))
            collecting = raw.rstrip().endswith("\\")
    call = " ".join(caller)
    check("the push is handed all three sizes through feed_size", call.count("feed_size ") == 3, call[:200])
    check("feed_size reads with stat and cannot fail", "stat -c %s" in text and "2>/dev/null || echo 0" in extract_function(text, "feed_size"))
    check("the directories are still re-created before the read", 'mkdir -p "$dir/logs" "$dir/win"' in text)

    print(f"{fails} failing")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
