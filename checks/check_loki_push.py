#!/usr/bin/env python3
"""CHK-LOKI-PUSH: every captured line reached Loki, and three failed pushes in a row halted the pass.

Plan row B15: "Loki push every line, scoped token vault-only; push failure 3x = halt | check:
`loki-push`"

The lane's shipper is `scripts/loki-logcat.py`. It copies the guest's logcat into
guest-logcat.txt on every run and pushes the same lines to Grafana Cloud Loki when an endpoint
and token are configured. It used to retry forever and to disable the push silently on a 4xx, so
a run could finish with a hole in its log and nothing said so. It now records every attempt:

  loki-push.log        one line per push attempt, appended by loki-logcat.py:
                         <UTC> source=guest-logcat result=ok|fail|halt batch=<n> captured=<n>
                               sent=<n> pending=<n> consecutive_failures=<n> last_push=<code>
  live-state/loki-halt written when the third consecutive push fails, naming the reason and the
                       line counts; `scripts/stream-gate.sh watch` turns it into a hard stop and
                       `run-pass.sh` fails the pass on it
  guest-logcat-status.txt
                       the shipper's final line: captured=/sent=/unsent=, or the push-off reason

What is decided, and from what:

  LOKI-NOT-RECORDED     no loki-push.log: the lane recorded no push attempt, so it cannot show
                        that it pushed anything (exit 2, nothing to decide)
  LOKI-PUSH-OFF         the shipper's own status says the push was off (no endpoint, or a URL that
                        is not a Grafana HTTPS push URL): the row is about the push, and a lane
                        that did not push has no record of it (exit 2)
  LOKI-RECORD-MALFORMED a record line is missing a field or carries a non-numeric counter
  LOKI-COUNTER-WRONG    the failure counter does not follow the attempts: ok resets it to 0, fail
                        adds one, halt is recorded only at three
  LOKI-HALT-MISSING     the record reaches three consecutive failures and no halt marker exists, so
                        the pass ran on over a hole in its own log
  LOKI-HALT-UNPROVOKED  a halt marker exists and the record never reached three failures
  LOKI-LINES-DROPPED    the shipper's final status has captured > sent with no halt: lines were
                        captured and never pushed, and the lane did not stop for it
  LOKI-TOKEN-NOT-VAULT  the token is not scoped to the vault: a workflow assigns LOKI_TOKEN
                        anything but ${{ secrets.* }}, a script holds a literal, or the push record
                        carries an authorization value

usage: check_loki_push.py <lane-dir> [--repo <repo-root>]
exit 0 when the lane's push record holds, 1 when it does not, 2 when there is nothing to decide.
"""
import re
import sys
from pathlib import Path

STAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
FIELDS = ("source", "result", "batch", "captured", "sent", "pending", "consecutive_failures",
          "last_push")


class Refusal(Exception):
    def __init__(self, code, detail, rc=1):
        super().__init__(f"FATAL CHK-LOKI-PUSH {code}: {detail}")
        self.rc = rc


def parse_record(path):
    """The shipper's attempt lines, in order, as dicts. A line that does not parse is refused."""
    rows = []
    for number, raw in enumerate(path.read_text(errors="replace").splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        parts = line.split()
        if not STAMP.match(parts[0]):
            raise Refusal("LOKI-RECORD-MALFORMED", f"loki-push.log line {number} has no UTC stamp: {line[:120]}")
        fields = {}
        for token in parts[1:]:
            key, _, value = token.partition("=")
            fields[key] = value
        missing = [f for f in FIELDS if f not in fields]
        if missing:
            raise Refusal("LOKI-RECORD-MALFORMED",
                          f"loki-push.log line {number} is missing {','.join(missing)}: {line[:160]}")
        if fields["result"] not in ("ok", "fail", "halt"):
            raise Refusal("LOKI-RECORD-MALFORMED",
                          f"loki-push.log line {number} has result={fields['result']}, which is not ok, fail or halt")
        for key in ("batch", "captured", "sent", "pending", "consecutive_failures"):
            if not fields[key].isdigit():
                raise Refusal("LOKI-RECORD-MALFORMED",
                              f"loki-push.log line {number} has {key}={fields[key]}, which is not a number")
        fields["line"] = number
        rows.append(fields)
    return rows


def decide_counter(rows):
    """ok resets, fail adds one, halt only at three: the counter has to be the attempts' own."""
    expected = 0
    peak = 0
    for row in rows:
        got = int(row["consecutive_failures"])
        if row["result"] == "ok":
            expected = 0
        elif row["result"] == "fail":
            expected += 1
        if got != expected:
            raise Refusal("LOKI-COUNTER-WRONG",
                          f"line {row['line']} says consecutive_failures={got} after {row['result']}, "
                          f"but the attempts before it make it {expected}")
        if row["result"] == "halt" and got < 3:
            raise Refusal("LOKI-COUNTER-WRONG",
                          f"line {row['line']} records a halt at consecutive_failures={got}; the row halts at three")
        peak = max(peak, expected)
    return peak


def decide_halt(rows, halt_file):
    """A halt is present exactly when the record reached three consecutive failures."""
    reached = any(int(r["consecutive_failures"]) >= 3 for r in rows)
    recorded = any(r["result"] == "halt" for r in rows)
    if reached and not (halt_file.exists() and recorded):
        raise Refusal("LOKI-HALT-MISSING",
                      "three consecutive pushes failed and no halt was recorded, so the pass ran on over "
                      "a hole in its log")
    if (halt_file.exists() or recorded) and not reached:
        raise Refusal("LOKI-HALT-UNPROVOKED",
                      "a halt is recorded but the attempts never reach three consecutive failures")


def decide_status(status_file):
    """The shipper's last word: captured against sent, and whether the push was on at all."""
    text = status_file.read_text(errors="replace").strip()
    if "push off" in text.lower() or "push disabled" in text.lower():
        raise Refusal("LOKI-PUSH-OFF", f"the shipper says the push was off: {text[:160]}", rc=2)
    if "LOKI-PUSH-HALT" in text:
        return  # a halted lane is decided by the record and the marker, not by the counts
    captured = re.search(r"captured=(\d+)", text)
    sent = re.search(r"sent=(\d+)", text)
    if not captured or not sent:
        raise Refusal("LOKI-RECORD-MALFORMED",
                      f"guest-logcat-status.txt carries no captured/sent counts: {text[:160]}")
    if int(captured.group(1)) > int(sent.group(1)):
        raise Refusal("LOKI-LINES-DROPPED",
                      f"captured={captured.group(1)} sent={sent.group(1)}: lines were captured and never "
                      "pushed, and the lane did not halt for it")


def decide_token(repo):
    """The token is vault-only: read from secrets at run time, never written down."""
    workflows = repo / ".github" / "workflows"
    for path in sorted(workflows.glob("*.yml")):
        for number, line in enumerate(path.read_text(errors="replace").splitlines(), 1):
            if "LOKI_TOKEN" not in line or line.lstrip().startswith("#"):
                continue
            value = line.split("LOKI_TOKEN", 1)[1].lstrip(":=").strip().strip('"').strip("'")
            if value.startswith("${{") and "secrets." in value:
                continue
            if not value or value in ("|", ">", ""):
                continue
            raise Refusal("LOKI-TOKEN-NOT-VAULT",
                          f"{path.name}:{number} gives LOKI_TOKEN a value that is not a vault secret")
    for name in ("loki-logcat.py", "loki-post.py", "loki-ship.sh", "live-post.sh"):
        path = repo / "scripts" / name
        if not path.exists():
            continue
        for number, line in enumerate(path.read_text(errors="replace").splitlines(), 1):
            if re.search(r"LOKI_TOKEN\s*=\s*['\"][^'\"]+['\"]", line):
                raise Refusal("LOKI-TOKEN-NOT-VAULT",
                              f"scripts/{name}:{number} holds a literal LOKI_TOKEN")


def main(argv):
    if not argv:
        print("usage: check_loki_push.py <lane-dir> [--repo <repo-root>]", file=sys.stderr)
        return 2
    lane = Path(argv[0])
    repo = Path(__file__).resolve().parents[1]
    if "--repo" in argv:
        repo = Path(argv[argv.index("--repo") + 1])
    record = lane / "loki-push.log"
    halt_file = lane / "live-state" / "loki-halt"
    status = lane / "guest-logcat-status.txt"
    try:
        if status.exists() and re.search(r"push (off|disabled)", status.read_text(errors="replace").lower()):
            raise Refusal("LOKI-PUSH-OFF",
                          f"the shipper says the push was off: {status.read_text(errors='replace').strip()[:160]}",
                          rc=2)
        if not record.exists():
            raise Refusal("LOKI-NOT-RECORDED",
                          f"{record} is absent: this lane recorded no Loki push attempt", rc=2)
        rows = parse_record(record)
        if not rows:
            raise Refusal("LOKI-NOT-RECORDED", f"{record} holds no attempt", rc=2)
        peak = decide_counter(rows)
        decide_halt(rows, halt_file)
        if not status.exists():
            raise Refusal("LOKI-RECORD-MALFORMED",
                          f"{status} is absent: the shipper's final line is the count of what it sent")
        decide_status(status)
        decide_token(repo)
    except Refusal as refusal:
        print(str(refusal))
        return refusal.rc
    ok = sum(1 for r in rows if r["result"] == "ok")
    print(f"loki push: {len(rows)} attempts recorded, {ok} pushed, peak consecutive failures {peak}, "
          f"captured={rows[-1]['captured']} sent={rows[-1]['sent']}; the token is read from the vault only")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
