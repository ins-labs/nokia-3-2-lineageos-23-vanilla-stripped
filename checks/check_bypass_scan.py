#!/usr/bin/env python3
"""CHK-BYPASS-SCAN: every process in a lane's process group carries an announced action id.

Rule: C8 in the plan's RULES.md (`bypass_scan`, section 15.5 rule 6). The rule, in the plan's
words: any process under the lane's own cgroup, owned by an operator uid, with no `ACTION_ID` in
`/proc/<pid>/environ` is `UNANNOUNCED` - recorded with pid, uid, comm and the first 200 bytes of
cmdline, and a FAIL for that cycle.

What this check decides, exactly: given the set of action ids a lane announced, and a snapshot of
that lane's process group, every process in the snapshot either (a) is exempt by comm/cmdline,
(b) is a kernel thread, or (c) carries an `ACTION_ID` that is *in the announced set*. Anything
else is one named `FATAL CHK-BYPASS-SCAN` line carrying pid, uid, comm and cmdline.

The announced set is what makes it a check. A process that carries `ACTION_ID=A-9999` when the
lane announced `A-0042` is unannounced just as surely as one carrying nothing: the plan's own
snippet only looks for the *presence* of the variable, which an operator sets by hand as easily
as the wrapper does. This check compares the value, and says which of the two it saw.

Two sources, because the proof has to be reproducible off a runner:

  --snapshot FILE   a captured process-group snapshot (JSON, see below). This is the evidence
                    form: a lane's cycle records the snapshot, the check reads it later on any
                    machine, and the verdict is the same. No /proc, no root, no runner.
  --pgid N          a live walk of /proc for processes whose process group is N.
  --cgroup PATH     a live walk of a cgroup's cgroup.procs files (the plan's own reading).

Snapshot format (JSON; one object, `procs` required):

  {"captured_at": "2026-12-22T05:00:00Z",
   "pgid": 4242,
   "procs": [{"pid": 4243, "ppid": 4242, "pgid": 4242, "uid": 1000,
              "comm": "adb", "cmdline": "adb -s emulator-5554 shell am start ...",
              "action_ids": ["A-0042"], "environ_readable": true}]}

`action_ids` is the list of `ACTION_ID=` values found in that process's environ. `environ_readable`
false means the capture could not read it - that is `UNANNOUNCED-CANNOT-PROVE`, never clean.

Exit: 0 clean; 30 one FATAL per offending process (BYPASS-UNANNOUNCED); 31 the scan could not
look (BYPASS-CANNOT-PROVE) - an unreadable cgroup, an unreadable environ, an empty snapshot, a
snapshot whose group is not the one asked for; 20 the check's own inputs are unusable.

What it cannot prove, stated plainly:

  - A snapshot only sees processes alive when it was taken. A short-lived unannounced process
    that exited before the capture is invisible to this check, and to any post-cycle scan.
  - `ACTION_ID` in an environ is inheritable and forgeable. A process started from a wrapper
    inherits its parent's id; an operator can export one by hand. This detects an accidental
    bypass (a direct `adb` under time pressure), not a deliberate one. Proof against a dishonest
    operator needs kernel-side execve auditing, which this check does not do.
  - It does not check that the announced id was ever announced *before* the process started, and
    it does not check that the command matches the announcement's `exact_command`. That is the
    announce/ack correlation in `announce-before-exec` and `ack_latency_s`, not this check.
  - It does not check that the process group it was given is the lane's own. Pointed at a wide
    root it will report unrelated processes, which is why the caller names the group and the
    snapshot records which one it captured.
"""
import argparse
import json
import sys
from pathlib import Path

ID = "CHK-BYPASS-SCAN"

EXIT_OK = 0
EXIT_UNANNOUNCED = 30
EXIT_CANNOT_PROVE = 31
EXIT_CONFIG = 20

# The plan's exemptions, by comm and by cmdline. Kernel threads are handled separately.
EXEMPT_COMM = {"qemu-system-aarch64", "qemu-system-aar", "logfwd", "logfwd.py",
               "loghb", "loghb.py", "logtest", "logtest.py", "actions.py"}
EXEMPT_CMDLINE = ("logfwd", "qemu-system", "loghb", "logtest", "actions.py")
CMD_PREVIEW = 200


class CannotProve(Exception):
    pass


def is_kernel_thread(proc):
    """Kernel threads have no cmdline, no environ and live under kthreadd (pid 2)."""
    if proc.get("pid") in (1, 2):
        return proc.get("pid") == 2
    return proc.get("ppid") == 2 and not (proc.get("cmdline") or "").strip()


def exempt(proc):
    comm = (proc.get("comm") or "").strip()
    cmd = proc.get("cmdline") or ""
    if comm in EXEMPT_COMM:
        return f"comm={comm}"
    for name in EXEMPT_CMDLINE:
        if name in cmd:
            return f"cmdline~{name}"
    return None


def read_announced(paths, inline):
    """The set of action ids the lane announced, from announce.jsonl files and --action-id."""
    ids = set()
    for raw in inline:
        value = raw.strip()
        if value:
            ids.add(value)
    for path in paths:
        p = Path(path)
        if not p.is_file():
            raise CannotProve(f"announce file {path} does not exist, so nothing is known to be "
                              f"announced")
        for n, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                raise CannotProve(f"{path}:{n} is not JSON, so the announce set is unknown")
            if not isinstance(rec, dict):
                raise CannotProve(f"{path}:{n} is not an announce object")
            aid = str(rec.get("action_id") or "").strip()
            if not aid:
                raise CannotProve(f"{path}:{n} has no action_id; an announce without an id "
                                  f"announces nothing")
            ids.add(aid)
    return ids


def action_ids_from_environ(environ):
    out = []
    for chunk in environ.split("\0"):
        if chunk.startswith("ACTION_ID="):
            out.append(chunk[len("ACTION_ID="):])
    return out


def snapshot_procs(path):
    p = Path(path)
    if not p.is_file():
        raise CannotProve(f"snapshot {path} does not exist")
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise CannotProve(f"snapshot {path} is not JSON: {exc}")
    if not isinstance(doc, dict):
        raise CannotProve(f"snapshot {path} is not a JSON object")
    procs = doc.get("procs")
    if not isinstance(procs, list):
        raise CannotProve(f"snapshot {path} has no `procs` list")
    if not procs:
        raise CannotProve(f"snapshot {path} holds no processes: an empty snapshot proves "
                          f"nothing about the group, so it cannot be reported clean")
    out = []
    for i, proc in enumerate(procs):
        if not isinstance(proc, dict):
            raise CannotProve(f"snapshot {path}: procs[{i}] is not an object")
        if not isinstance(proc.get("pid"), int):
            raise CannotProve(f"snapshot {path}: procs[{i}] has no integer pid")
        if "action_ids" not in proc and proc.get("environ_readable") is not False:
            raise CannotProve(f"snapshot {path}: procs[{i}] (pid {proc['pid']}) records neither "
                              f"action_ids nor environ_readable; the capture did not say")
        ids = proc.get("action_ids") or []
        if not isinstance(ids, list):
            raise CannotProve(f"snapshot {path}: procs[{i}] action_ids is not a list")
        proc = dict(proc)
        proc["action_ids"] = [str(a) for a in ids]
        out.append(proc)
    return out, doc.get("pgid")


def proc_stat_pgrp(pid):
    try:
        stat = Path(f"/proc/{pid}/stat").read_text(errors="replace")
    except OSError:
        return None
    # comm may contain spaces and parentheses; fields resume after the last ')'
    try:
        tail = stat[stat.rindex(")") + 2:].split()
        return int(tail[2])  # state, ppid, pgrp
    except (ValueError, IndexError):
        return None


def proc_from_pid(pid):
    base = Path(f"/proc/{pid}")
    try:
        comm = (base / "comm").read_text(errors="replace").strip()
    except OSError:
        return None
    try:
        status = (base / "status").read_text(errors="replace").splitlines()
        uid = next(int(l.split()[1]) for l in status if l.startswith("Uid:"))
        ppid = next(int(l.split()[1]) for l in status if l.startswith("PPid:"))
    except (OSError, StopIteration, ValueError, IndexError):
        return None
    try:
        cmd = (base / "cmdline").read_bytes().replace(b"\0", b" ").decode(
            "utf-8", "replace").strip()
    except OSError:
        cmd = ""
    readable, ids = True, []
    try:
        ids = action_ids_from_environ((base / "environ").read_bytes().decode(
            "utf-8", "replace"))
    except OSError:
        readable = False
    return {"pid": int(pid), "ppid": ppid, "pgid": proc_stat_pgrp(pid), "uid": uid,
            "comm": comm, "cmdline": cmd, "action_ids": ids, "environ_readable": readable}


def live_pgid(pgid):
    procs = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        if proc_stat_pgrp(entry.name) != pgid:
            continue
        proc = proc_from_pid(entry.name)
        if proc is not None:
            procs.append(proc)
    if not procs:
        raise CannotProve(f"no processes found in process group {pgid}; a live walk that finds "
                          f"nothing cannot be reported clean")
    return procs, pgid


def live_cgroup(path):
    base = Path(path)
    if not base.exists():
        raise CannotProve(f"cgroup {path} does not exist")
    files = list(base.rglob("cgroup.procs"))
    if not files:
        raise CannotProve(f"cgroup {path} holds no cgroup.procs; the lane's own cgroup was not "
                          f"readable")
    procs, seen = [], set()
    for f in files:
        try:
            pids = f.read_text().split()
        except OSError:
            raise CannotProve(f"cgroup {path}: {f} could not be read")
        for pid in pids:
            if not pid.isdigit() or pid in seen:
                continue
            seen.add(pid)
            proc = proc_from_pid(pid)
            if proc is not None:
                procs.append(proc)
    if not procs:
        raise CannotProve(f"cgroup {path} lists processes that are already gone; nothing to "
                          f"prove")
    return procs, None


def judge(procs, announced, operator_uids):
    """Every non-exempt operator process must carry an announced action id."""
    findings, exempted, skipped = [], [], 0
    for proc in procs:
        if is_kernel_thread(proc):
            skipped += 1
            continue
        if operator_uids and proc.get("uid") not in operator_uids:
            skipped += 1
            continue
        why = exempt(proc)
        if why:
            exempted.append((proc, why))
            continue
        pid = proc["pid"]
        comm = (proc.get("comm") or "?").strip()
        cmd = (proc.get("cmdline") or "")[:CMD_PREVIEW]
        uid = proc.get("uid")
        if proc.get("environ_readable") is False:
            raise CannotProve(f"pid {pid} ({comm}, uid {uid}) has an unreadable environ; a "
                              f"process that cannot be read is not a process that is clean")
        ids = proc.get("action_ids") or []
        if not ids:
            findings.append((proc, "no-action-id", ""))
        else:
            unannounced = [i for i in ids if i not in announced]
            if unannounced:
                findings.append((proc, "unannounced-action-id", ",".join(unannounced)))
    return findings, exempted, skipped


def main(argv):
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("--snapshot", action="append", default=[])
    ap.add_argument("--pgid", type=int, default=None)
    ap.add_argument("--cgroup", default=None)
    ap.add_argument("--announce", action="append", default=[])
    ap.add_argument("--action-id", action="append", default=[])
    ap.add_argument("--operator-uid", action="append", default=[], type=int)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("-h", "--help", action="store_true")
    args, unknown = ap.parse_known_args(argv)
    if args.help:
        print(__doc__)
        return EXIT_OK
    if unknown:
        print(f"FATAL {ID} CONFIG unknown argument(s): {' '.join(unknown)}", file=sys.stderr)
        return EXIT_CONFIG
    sources = [bool(args.snapshot), args.pgid is not None, bool(args.cgroup)]
    if sum(sources) != 1:
        print(f"FATAL {ID} CONFIG give exactly one of --snapshot, --pgid, --cgroup "
              f"(got {sum(sources)}); the group scanned has to be named", file=sys.stderr)
        return EXIT_CONFIG
    if not args.announce and not args.action_id:
        print(f"FATAL {ID} CONFIG no announced action ids: pass --announce FILE (announce.jsonl) "
              f"or --action-id ID. With nothing announced every process in the group is "
              f"unannounced, which is the correct verdict and almost never the intended one",
              file=sys.stderr)
        return EXIT_CONFIG

    try:
        announced = read_announced(args.announce, args.action_id)
        if not announced:
            raise CannotProve("the announce source yielded no action ids; an empty announce set "
                              "would call every process unannounced, so the capture is wrong")
        if args.snapshot:
            procs, snap_pgid = [], None
            for path in args.snapshot:
                got, pgid = snapshot_procs(path)
                if snap_pgid is None:
                    snap_pgid = pgid
                elif pgid is not None and snap_pgid is not None and pgid != snap_pgid:
                    raise CannotProve(f"snapshots disagree on the process group: {snap_pgid} vs "
                                      f"{pgid}; they are not one group")
                procs.extend(got)
            group = snap_pgid
        elif args.pgid is not None:
            procs, group = live_pgid(args.pgid)
        else:
            procs, group = live_cgroup(args.cgroup)
        findings, exempted, skipped = judge(procs, announced, set(args.operator_uid))
    except CannotProve as exc:
        print(f"FATAL {ID} BYPASS-CANNOT-PROVE UNANNOUNCED-CANNOT-PROVE {exc}", file=sys.stderr)
        return EXIT_CANNOT_PROVE

    if args.json:
        print(json.dumps({"check": ID, "group": group, "announced": sorted(announced),
                          "procs": len(procs), "exempt": len(exempted), "skipped": skipped,
                          "unannounced": [{"pid": p["pid"], "uid": p.get("uid"),
                                           "comm": p.get("comm"),
                                           "cmdline": (p.get("cmdline") or "")[:CMD_PREVIEW],
                                           "reason": r, "action_ids": a}
                                          for p, r, a in findings]}, indent=2))

    for proc, reason, ids in findings:
        detail = f" ACTION_ID={ids}" if ids else ""
        print(f"FATAL {ID} BYPASS-UNANNOUNCED pid={proc['pid']} uid={proc.get('uid')} "
              f"comm={proc.get('comm') or '?'} reason={reason}{detail} "
              f"cmd={(proc.get('cmdline') or '')[:CMD_PREVIEW]!r}", file=sys.stderr)

    if findings:
        print(f"{ID}: {len(findings)} unannounced process(es) in group {group}; announced ids: "
              f"{', '.join(sorted(announced)) or '(none)'}; every one of them is a FAIL for the "
              f"cycle, and the lane halts", file=sys.stderr)
        return EXIT_UNANNOUNCED
    print(f"PASS {ID} {len(procs)} process(es) in group {group}: every non-exempt operator "
          f"process carries an announced action id ({len(exempted)} exempt, {skipped} filtered "
          f"by uid or kernel thread); announced ids: {', '.join(sorted(announced))}")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
