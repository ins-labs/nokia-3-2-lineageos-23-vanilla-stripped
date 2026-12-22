#!/usr/bin/env python3
"""Materialise one case for CHK-ANNOUNCE-EXEC's proof, on the fixtures CHK-BYPASS-SCAN uses.

The two records this check reads are the ones the bypass scan already has - the same lane's
announcements and the same process-group snapshot - so the cases are built from those files and
change one thing each. The execution times are added here rather than in the shared fixture: the
bypass scan does not read them, and a fixture that changed under it would make its own proof a
different proof.

  usage: checks/fixtures/announce-exec/make_case.py <dir> <case>

Cases: pass-clean, exec-not-recorded, exec-before-announce, cmd-mismatch, duplicate-id,
fractional-utc, missing-effect, no-snapshot.
"""
import copy
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SHARED = HERE.parent / "bypass"

EXEC_UTC = "2026-12-22T01:59:12Z"
EXEC_MONO = 123457.0


def load():
    records = [json.loads(line) for line in
               (SHARED / "announce.jsonl").read_text(encoding="utf-8").split("\n") if line.strip()]
    snapshot = json.loads((SHARED / "clean.json").read_text(encoding="utf-8"))
    return records, snapshot


def executed_ids(snapshot):
    ids = set()
    for proc in snapshot["procs"]:
        ids.update(proc.get("action_ids") or [])
    return ids


def build(case, root):
    records, snapshot = load()
    ran = executed_ids(snapshot)
    for record in records:
        if record["action_id"] in ran:
            record["exec_utc"] = EXEC_UTC
            record["exec_mono"] = EXEC_MONO

    if case == "pass-clean":
        pass
    elif case == "exec-not-recorded":
        for record in records:
            record.pop("exec_utc", None)
            record.pop("exec_mono", None)
    elif case == "exec-before-announce":
        for record in records:
            if "exec_utc" in record:
                record["exec_utc"] = "2026-12-22T01:59:09Z"
                record["exec_mono"] = 123455.0
    elif case == "cmd-mismatch":
        for proc in snapshot["procs"]:
            if proc.get("action_ids") == ["A-0042"]:
                proc["cmdline"] = "adb -s emulator-5554 shell am start -n com.android.settings/.SettingsActivity"
    elif case == "duplicate-id":
        again = copy.deepcopy(records[0])
        again["announce_utc"] = "2026-12-22T01:59:20Z"
        records.append(again)
    elif case == "fractional-utc":
        records[0]["announce_utc"] = "2026-12-22T01:59:11.412Z"
    elif case == "missing-effect":
        records[0].pop("expected_effect", None)
    elif case == "no-snapshot":
        snapshot = {"captured_at": "2026-12-22T02:00:05Z", "pgid": 4242}
    else:
        raise SystemExit(f"unknown case {case!r}")

    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    with (root / "announce.jsonl").open("w", encoding="utf-8") as stream:
        for record in records:
            stream.write(json.dumps(record, sort_keys=True) + "\n")
    (root / "snapshot.json").write_text(json.dumps(snapshot, indent=1, sort_keys=True) + "\n")
    return root


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    print(build(sys.argv[2], sys.argv[1]))
