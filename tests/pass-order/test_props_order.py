#!/usr/bin/env python3
"""Props must be read before the live session can eat the pass budget.

Run 50736795863 showed the coupling end to end: the pass runs under
`timeout --signal=TERM --kill-after=60 4200` (.github/workflows/harness.yml:337), it reached
boot_completed 1540s in, the live session then started with minutes=60 so its own deadline was
940s past the budget's end, and `read_image_adb_props` sat after that session. The pass was
killed at the 4200s mark with rc=124 and the artifact carried no device-props.txt and no
adb-image-transport.log at all.

Each check below fails on that code and passes once props is read before the session.
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def run_pass() -> str:
    return (ROOT / "scripts/run-pass.sh").read_text()


def vm_sh() -> str:
    return (ROOT / "scripts/vm.sh").read_text()


def check_props_before_session():
    text = run_pass()
    props = text.find('read_image_adb_props "$OUT"')
    session = text.find('live-session.sh')
    if props < 0:
        return False, "no read_image_adb_props call found in scripts/run-pass.sh"
    if session < 0:
        return False, "no live-session.sh call found in scripts/run-pass.sh"
    if props > session:
        return False, (
            "read_image_adb_props is called after live-session.sh "
            f"(props at byte {props}, session at byte {session}); a 60-minute session inside a "
            "4200s budget kills the pass before props runs"
        )
    return True, f"props at byte {props} comes before the session at byte {session}"


def check_readiness_wait():
    text = run_pass()
    if "wait_for_image_adb_ready" not in text:
        return False, (
            "no bounded wait for the guest's post-capture adb readiness before props; the guest "
            "only reports adb_enabled=1 after its own capture (run 50736795863: uptime 1305)"
        )
    if "ADB_PROPS_WAIT_SECONDS" not in text:
        return False, "the readiness wait has no configurable budget (ADB_PROPS_WAIT_SECONDS)"
    return True, "bounded readiness wait present before the props read"


def check_fresh_means_post_flash():
    text = vm_sh()
    body = text[text.find("read_image_adb_props()"):]
    if "image-serial-offset.txt" not in body:
        return False, (
            "read_image_adb_props anchors freshness on the file size at call time, so a sample "
            "that appeared while the pass waited for adb is treated as stale and the read times out"
        )
    return True, "read_image_adb_props treats post-flash as fresh, using image-serial-offset.txt"


def check_term_names_the_killer():
    text = run_pass()
    m = re.search(r"^trap\s+(.+?)\s+TERM\s*$", text, re.M)
    if not m:
        return False, "no TERM trap found in scripts/run-pass.sh"
    target = m.group(1).strip()
    if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", target):
        # a handler function: read its body, which is what actually runs on SIGTERM
        f = re.search(rf"^{re.escape(target)}\(\)\s*\{{(.*?)^\}}", text, re.M | re.S)
        if not f:
            return False, f"the TERM trap names {target}, but no such function body was found"
        handler = f.group(0)
    else:
        handler = target
    if "HARNESS-STREAM-GATE attempt stopped" in handler:
        return False, (
            "the TERM trap blames the stream gate: it prints 'HARNESS-STREAM-GATE attempt "
            "stopped: a log stream ended mid-attempt' for a SIGTERM the pass wrapper's timeout "
            "sent, on a lane whose gate state read guest:ok"
        )
    if "timeout" not in handler.lower() and "budget" not in handler.lower():
        return False, "the TERM trap does not name the timeout that actually sends the signal"
    if "gate" not in handler.lower():
        return False, "the TERM trap does not cite the gate state it read"
    return True, "the TERM trap names the timeout and cites the gate state"


CHECKS = [
    ("props-before-session", check_props_before_session),
    ("readiness-wait", check_readiness_wait),
    ("fresh-means-post-flash", check_fresh_means_post_flash),
    ("term-names-the-killer", check_term_names_the_killer),
]


def main() -> int:
    failed = 0
    for name, fn in CHECKS:
        ok, detail = fn()
        print(f"{'PASS' if ok else 'FAIL'} {name}: {detail}")
        if not ok:
            failed += 1
    print(f"{len(CHECKS) - failed}/{len(CHECKS)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
