#!/usr/bin/env python3
"""The system_server sampler must be tight enough to see a 12-second disappearance and must
carry the evidence out, not just the verdict.

Run 50746900288 showed system_server present at uptime 1500 and absent at 1512, with every adb
shell call returning `error: closed`, so the console plus the 9p share is the only channel that
can answer why. These checks fail on the code that let that gap through.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GUEST = ROOT / "scripts/harness-vendor/harness-win.sh"


def text() -> str:
    return GUEST.read_text()


def check_sampler_started():
    t = text()
    if "sample_system_server &" not in t:
        return False, "no background sample_system_server start in harness-win.sh"
    return True, "sampler started in the background"


def check_cadence():
    t = text()
    body = t[t.find("sample_system_server()"):]
    if "sleep 2" not in body:
        return False, "sampler cadence is not 2s; a 12-second disappearance can fall between samples"
    if "sleep 8" in body.split("sample_system_server &")[0][-400:]:
        return False, "sampler still uses the 8s observe_stability cadence"
    return True, "sampler cadence is 2s"


def check_every_sample_recorded():
    t = text()
    if "ss-samples.txt" not in t:
        return False, "no per-sample record file"
    if "uptime=$ss_up pids=$ss_pids" not in t:
        return False, "sample record does not carry uptime and the pid list"
    return True, "every sample recorded with uptime and pid list"


def check_transition_dumps():
    t = text()
    if "HARNESS-SS-TRANSITION" not in t:
        return False, "no transition marker with before/after pids"
    for suffix in ("-logcat.txt", "-dmesg.txt", "-init.txt"):
        if f"ss-dump-$ss_up{suffix}" not in t:
            return False, f"transition dump missing {suffix}"
    return True, "transition dumps for logcat, dmesg and init, named for the transition uptime"


def check_gap_recorded():
    t = text()
    if "HARNESS-SS-DUMP" not in t or "gap_s=" not in t:
        return False, "the sampling gap the dump caused is not recorded"
    return True, "the gap the dump caused is measured and printed"


def check_share_used():
    t = text()
    if "/mnt/host/ss-" not in t:
        return False, "dumps are not written to the 9p share the artifact collects"
    return True, "dumps land on the 9p share"


CHECKS = [
    ("sampler-started", check_sampler_started),
    ("cadence-2s", check_cadence),
    ("every-sample-recorded", check_every_sample_recorded),
    ("transition-dumps", check_transition_dumps),
    ("gap-recorded", check_gap_recorded),
    ("share-used", check_share_used),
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
