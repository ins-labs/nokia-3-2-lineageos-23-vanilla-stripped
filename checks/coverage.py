#!/usr/bin/env python3
"""checks/coverage.py - the enforcement gate.

The plan (moos-labs/gsi-boot-review, RULES.md) states 79 rules and, for each one, what enforces
it. This gate reads that file at the commit pinned in checks/rules.lock, reads what this
repository can actually run, and reports the difference as one number:

    coverage: <rows with a landed, invoked check> / <rows>

Every number in its output is counted from the two files. None of it is an estimate.

What it fails on, each with its own exit code:

  10  a row names no check at all and is not declared UNENFORCED   (RULE-WITHOUT-CHECK)
  11  a registered check serves no row and is not machinery        (CHECK-ORPHANED)
  12  a registered check is invoked by nothing                     (CHECK-NOT-INVOKED)
  13  the plan or a check moved since the lock                     (DRIFT)
  14  a claim cites an epoch that is not the lock's                (RULES_STALE)
  15  a claim has no answer, or the challenge came too early       (PROBE_UNANSWERED)
  16  an answer does not match the challenge it claims to answer   (PROBE_STALE)
  17  a token in the plan's Enforcement column is not classified   (TOKEN_UNCLASSIFIED)
  18  an answer is consistent with a superseded revision            (PROBE_SUPERSEDED)
  19  a row is enforced by a check id that is not in the registry    (CHECK-UNREGISTERED)
  20  the gate could not read its inputs                           (CONFIG)

20 is not a coverage condition: it means the gate is broken or its inputs are missing, so a
broken gate is never mistaken for a passing one.

Coverage itself is reported, not gated. The plan already says which rules have no check
(UNENFORCED) and which name a check that is not landed; failing the build for those would make
the build red for the state the plan describes on purpose, and a build nobody can merge is a
build nobody reads. `--min-coverage N` is that number used as a threshold and nothing more: it
does not decide whether a lane may start.

The lane bar is a different question from that number. The ruling is: a lane is allowed when the
rows its own steps rely on are enforced, not when the plan is 79/79. A lane declares those rows
in `checks/lanes/<lane>.yml` (a `lane:` name, one `rows:` list of plan row ids, and an optional
`gaps:` list) and `--lane <manifest>` admits it only when every declared row is runnable. Its
refusals have their own codes, above 30, so a lane refusal is never read as a gate failure:

  30  LANE-MANIFEST-EMPTY         the manifest declares no rows
  31  LANE-MANIFEST-MALFORMED     not `lane:` plus one `rows:` list, or an item that is not a row id
  32  LANE-ROW-UNKNOWN            a declared row is not in the plan
  33  LANE-ROW-DUPLICATE          a row is declared twice
  34  LANE-ROW-UNENFORCED         a declared row has no landed, invoked check
  35  LANE-MANIFEST-MISSING       there is no manifest at that path
  36  LANE-GATE-UNSOUND           the gate itself has findings, so no lane is admitted on its numbers
  37  LANE-OVERRIDE-UNATTRIBUTED  `--allow-pre-rules` was set with no reason
  38  LANE-STEP-GAP               a step's reliance has no plan row, and the manifest says so

A `gaps:` entry is the honest alternative to guessing a row: one line naming the step and what
the plan does not name for it. A manifest that carries one is refused, because a gap is a row
that does not exist yet, and it is refused even under `--allow-pre-rules`: the override exists to
start a lane on rows that are written down and not enforced, not to start it on rows nobody has
written. A manifest with `gaps: []` declares that every step's reliance is named.

`--allow-pre-rules` waives 34 only, and only with a reason: it prints PRE-RULES with the flag's
value, the reason as it was read, and the exact rows it went past, into the log and into the step
summary. It never waives a missing or
malformed manifest, an unknown row, an unsound gate or a declared gap, because a bare override
that admits a lane without saying what it skipped is the switch this bar exists to replace.

The three enforcement buckets, because not every token in the plan is a check:

  runnable     the token resolves to a check registered in checks/registry.yml that this
               repository can run and that something invokes. Only these count as coverage.
  not-a-check  the token is a field, a function or a code symbol (`ack_latency_s`, `alive()`,
               `ctxverify main()`). The row is reported, never counted as coverage.
  not-landed   the token is the name of a check that does not exist in this repository yet.
               The row is UNENFORCED until that check lands.

Anything else is TOKEN_UNCLASSIFIED: the gate refuses to bucket a token it has not been told
about, because a silent fourth bucket is how a coverage number starts lying.

Usage:
  checks/coverage.py                   run the gate
  checks/coverage.py --update-lock     rewrite checks/rules.lock from the current tree
  checks/coverage.py --rules-file P    read the plan from P instead of the lock's source
  checks/coverage.py --min-coverage N  exit 1 when coverage is below N percent
  checks/coverage.py --lane M          admit one lane on the rows M declares, or refuse it
  checks/coverage.py --lane M --allow-pre-rules --allow-pre-rules-reason TEXT
                                       admit a lane anyway, stamped PRE-RULES with the rows past
  checks/coverage.py --now T           treat T as now when judging a pending claim
  checks/coverage.py --help            this text
"""
import argparse
import hashlib
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

EXIT_OK = 0
EXIT_RULE_WITHOUT_CHECK = 10
EXIT_CHECK_ORPHANED = 11
EXIT_CHECK_NOT_INVOKED = 12
# 39: a registered check that is not executable. CHK-CHECKS-EXECUTABLE catches this in CI, and on
# 2026-12-22 a new check landed mode 100644 and failed the run at step 7 while this gate passed the
# same tree - so the gate could not see the one thing that made the tree unrunnable. It sees it now.
EXIT_CHECK_NOT_EXECUTABLE = 39
EXIT_DRIFT = 13
EXIT_RULES_STALE = 14
EXIT_PROBE_UNANSWERED = 15
EXIT_PROBE_STALE = 16
EXIT_PROBE_SUPERSEDED = 18
EXIT_TOKEN_UNCLASSIFIED = 17
EXIT_CHECK_UNREGISTERED = 19
EXIT_CONFIG = 20

# The lane bar's own codes. Above 30 so that a lane refusal can never be mistaken for one of the
# gate's conditions: the gate says whether the plan is consistently mapped, the lane bar says
# whether one named lane may start.
EXIT_LANE_MANIFEST_EMPTY = 30
EXIT_LANE_MANIFEST_MALFORMED = 31
EXIT_LANE_ROW_UNKNOWN = 32
EXIT_LANE_ROW_DUPLICATE = 33
EXIT_LANE_ROW_UNENFORCED = 34
EXIT_LANE_MANIFEST_MISSING = 35
EXIT_LANE_GATE_UNSOUND = 36
EXIT_LANE_OVERRIDE_UNATTRIBUTED = 37
EXIT_LANE_STEP_GAP = 38
LANE_KEYS = ("lane", "rows", "gaps")

LOCK = "checks/rules.lock"
REGISTRY = "checks/registry.yml"
TOKENS = "checks/tokens.yml"
UNENFORCED = "UNENFORCED.md"
EPOCH_CHECK = "checks/check_context_epoch.py"
COMMIT_IN_URL = re.compile(r"/([0-9a-f]{40})/")
ROW_ID = re.compile(r"^[A-Z]+[0-9]+$")
TOKEN = re.compile(r"`([^`]+)`")
KINDS = ("runnable", "not-a-check", "not-landed")


# --------------------------------------------------------------------------------------
# YAML subset: nested maps, lists of maps, lists of scalars, inline lists, # comments
# --------------------------------------------------------------------------------------
class YamlError(Exception):
    pass


def _strip_comment(line):
    out, quote, prev = [], None, " "
    for ch in line:
        if quote:
            out.append(ch)
            if ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
            out.append(ch)
        elif ch == "#" and prev in " \t":
            break
        else:
            out.append(ch)
        prev = ch
    return "".join(out).rstrip()


def _unquote(s):
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "\"'":
        return s[1:-1]
    return s


def _scalar(s):
    s = s.strip()
    if s.startswith("[") and s.endswith("]"):
        inner = s[1:-1].strip()
        return [] if not inner else [_unquote(x.strip()) for x in inner.split(",")]
    return _unquote(s)


def parse_yaml(text, where):
    rows = []
    for n, raw in enumerate(text.split("\n"), 1):
        if not raw.strip():
            continue
        stripped = raw.lstrip(" ")
        if "\t" in raw[: len(raw) - len(stripped)]:
            raise YamlError(f"{where}:{n}: tab in indentation")
        line = _strip_comment(raw)
        if not line.strip():
            continue
        rows.append([len(line) - len(line.lstrip(" ")), line.strip(), n])
    if not rows:
        return {}
    value, idx = _parse_block(rows, 0, rows[0][0], where)
    if idx != len(rows):
        raise YamlError(f"{where}:{rows[idx][2]}: unexpected indentation")
    return value


def _parse_block(rows, i, indent, where):
    if rows[i][1].startswith("- "):
        return _parse_list(rows, i, indent, where)
    return _parse_map(rows, i, indent, where)


def _parse_map(rows, i, indent, where):
    out = {}
    while i < len(rows) and rows[i][0] == indent and not rows[i][1].startswith("- "):
        ind, content, n = rows[i]
        if ":" not in content:
            raise YamlError(f"{where}:{n}: expected 'key: value', got {content!r}")
        key, _, rest = content.partition(":")
        key, rest = key.strip(), rest.strip()
        i += 1
        if rest:
            out[key] = _scalar(rest)
        elif i < len(rows) and rows[i][0] > indent:
            out[key], i = _parse_block(rows, i, rows[i][0], where)
        else:
            out[key] = ""
    if i < len(rows) and rows[i][0] > indent:
        raise YamlError(f"{where}:{rows[i][2]}: unexpected indentation")
    return out, i


def _parse_list(rows, i, indent, where):
    out = []
    while i < len(rows) and rows[i][0] == indent and rows[i][1].startswith("- "):
        ind, content, n = rows[i]
        body = content[2:].strip()
        if not body:
            raise YamlError(f"{where}:{n}: empty list item")
        if ":" in body and body[0] not in "\"'":
            rows[i] = [ind + 2, body, n]
            value, i = _parse_map(rows, i, ind + 2, where)
            out.append(value)
        else:
            out.append(_scalar(body))
            i += 1
    return out, i


# --------------------------------------------------------------------------------------
# the plan
# --------------------------------------------------------------------------------------
def normalise(text):
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in text.strip().split("\n")]
    return "\n".join(ln for ln in lines if ln)


def digest(text):
    return hashlib.sha256(normalise(text).encode("utf-8")).hexdigest()


def file_digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def parse_plan(markdown, where):
    """Rows from a `| # | Rule | Enforcement |` table, one per plan rule.

    Strict on purpose: a `|` line that is not a row, a row whose id is not a row id, or an
    Enforcement cell that is neither UNENFORCED nor `check: ...` is a named error with its line
    number. A parser that skips what it does not understand reports coverage over a file it
    did not read.
    """
    rows, errors = {}, []
    section = None
    for n, line in enumerate(markdown.split("\n"), 1):
        if line.startswith("## "):
            section = line[3:].strip()
            continue
        if not line.startswith("|"):
            continue
        parts = line.split("|")
        if len(parts) < 5:
            errors.append(f"{where}:{n}: table line has {len(parts) - 2} cells, want 3: "
                          f"{line.strip()[:80]}")
            continue
        cells = [p.strip() for p in parts[1:-1]]
        if cells[0] in ("#", "") or set(cells[0]) <= set("-: "):
            continue  # header or separator
        rid, text, enforcement = cells[0], cells[1], cells[2]
        if not ROW_ID.match(rid):
            errors.append(f"{where}:{n}: {rid!r} is not a row id (want something like A1)")
            continue
        if rid in rows:
            errors.append(f"{where}:{n}: row {rid} appears twice")
            continue
        if not text:
            errors.append(f"{where}:{n}: row {rid} has no rule text")
            continue
        low = enforcement.lower()
        if low.startswith("unenforced"):
            rows[rid] = {"section": section, "text": text, "enforcement": enforcement,
                         "tokens": [], "declared_unenforced": True, "not_landed": False,
                         "line": n}
            continue
        if not low.startswith("check:"):
            errors.append(f"{where}:{n}: row {rid} enforcement is neither UNENFORCED nor "
                          f"`check: ...`: {enforcement[:80]!r}")
            continue
        tokens = TOKEN.findall(enforcement)
        rows[rid] = {"section": section, "text": text, "enforcement": enforcement,
                     "tokens": tokens, "declared_unenforced": False,
                     "not_landed": "not landed" in low, "line": n}
    return rows, errors


def load_source(lock, root, override):
    """The plan's markdown as bytes, as text, and where it came from."""
    if override:
        path = Path(override)
        if not path.is_absolute():
            path = root / path
        if not path.is_file():
            raise SystemExit(f"FATAL COVERAGE-SOURCE {path} does not exist")
        raw = path.read_bytes()
        return raw, raw.decode("utf-8"), str(path)

    url = (lock.get("rules_url") or "").strip()
    if not url:
        raise SystemExit("FATAL COVERAGE-SOURCE checks/rules.lock has no rules_url")
    if url.startswith("file:"):
        path = root / url[len("file:"):]
        if not path.is_file():
            raise SystemExit(f"FATAL COVERAGE-SOURCE {url} does not exist in the tree")
        raw = path.read_bytes()
        return raw, raw.decode("utf-8"), url
    if not url.startswith(("https://", "http://")):
        raise SystemExit(f"FATAL COVERAGE-SOURCE rules_url must be file: or https://, got {url}")
    if not COMMIT_IN_URL.search(url):
        raise SystemExit(
            "FATAL COVERAGE-SOURCE rules_url is not pinned by commit SHA. The plan's RULES.md "
            "must be read at a 40-character commit, never a branch or a tag that can move:\n"
            f"  {url}")
    try:
        with urllib.request.urlopen(url, timeout=30) as resp:
            raw = resp.read()
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError) as exc:
        raise SystemExit(f"FATAL COVERAGE-SOURCE could not read {url}: {exc}")
    return raw, raw.decode("utf-8"), url


# --------------------------------------------------------------------------------------
# findings
# --------------------------------------------------------------------------------------
class Findings:
    def __init__(self):
        self.items = []  # (code, reason, raw_line_or_None)
        self.notes = []  # informational lines from a check; never a finding

    def add(self, code, reason):
        self.items.append((code, reason, None))

    def add_raw(self, code, line):
        self.items.append((code, line, line))

    def note(self, line):
        self.notes.append(line)

    def codes(self):
        return sorted({c for c, _, _ in self.items})

    def exit_code(self):
        codes = self.codes()
        # TOKEN_UNCLASSIFIED first among the semantic codes: an unclassified name is why the
        # conditions downstream of it fire, so the exit code names the cause, not the symptom.
        for code in (EXIT_TOKEN_UNCLASSIFIED, EXIT_RULE_WITHOUT_CHECK, EXIT_CHECK_UNREGISTERED,
                     EXIT_CHECK_ORPHANED,
                     EXIT_CHECK_NOT_EXECUTABLE, EXIT_CHECK_NOT_INVOKED, EXIT_DRIFT,
                     EXIT_RULES_STALE,
                     EXIT_PROBE_UNANSWERED, EXIT_PROBE_SUPERSEDED, EXIT_PROBE_STALE):
            if code in codes:
                return code
        return EXIT_OK


LANE_TITLES = {
    EXIT_LANE_MANIFEST_EMPTY: "LANE-MANIFEST-EMPTY",
    EXIT_LANE_MANIFEST_MALFORMED: "LANE-MANIFEST-MALFORMED",
    EXIT_LANE_ROW_UNKNOWN: "LANE-ROW-UNKNOWN",
    EXIT_LANE_ROW_DUPLICATE: "LANE-ROW-DUPLICATE",
    EXIT_LANE_ROW_UNENFORCED: "LANE-ROW-UNENFORCED",
    EXIT_LANE_MANIFEST_MISSING: "LANE-MANIFEST-MISSING",
    EXIT_LANE_GATE_UNSOUND: "LANE-GATE-UNSOUND",
    EXIT_LANE_OVERRIDE_UNATTRIBUTED: "LANE-OVERRIDE-UNATTRIBUTED",
    EXIT_LANE_STEP_GAP: "LANE-STEP-GAP",
}

# Which refusal a lane reports when it has more than one: the same convention as the gate, one
# number names the first thing to fix. A manifest that is not there, or not a manifest, is fixed
# before any row in it is worth arguing about; a gate that is itself failing is fixed before any
# row is judged, because a lane admitted on numbers the gate could not produce is admitted on
# nothing. A declared gap comes before an unenforced row because it is the deeper problem: no
# amount of check landing admits a lane whose step the plan has no row for, and unlike an
# unenforced row it cannot be taken past with an override.
LANE_ORDER = (EXIT_LANE_MANIFEST_MISSING, EXIT_LANE_MANIFEST_MALFORMED,
              EXIT_LANE_MANIFEST_EMPTY, EXIT_LANE_ROW_DUPLICATE, EXIT_LANE_GATE_UNSOUND,
              EXIT_LANE_ROW_UNKNOWN, EXIT_LANE_STEP_GAP, EXIT_LANE_ROW_UNENFORCED,
              EXIT_LANE_OVERRIDE_UNATTRIBUTED)

TITLES = {
    EXIT_RULE_WITHOUT_CHECK: "RULE-WITHOUT-CHECK",
    EXIT_CHECK_ORPHANED: "CHECK-ORPHANED",
    EXIT_CHECK_NOT_INVOKED: "CHECK-NOT-INVOKED",
    EXIT_CHECK_NOT_EXECUTABLE: "CHECK-NOT-EXECUTABLE",
    EXIT_DRIFT: "DRIFT",
    EXIT_RULES_STALE: "RULES_STALE",
    EXIT_PROBE_UNANSWERED: "PROBE_UNANSWERED",
    EXIT_PROBE_STALE: "PROBE_STALE",
    EXIT_PROBE_SUPERSEDED: "PROBE_SUPERSEDED",
    EXIT_TOKEN_UNCLASSIFIED: "TOKEN_UNCLASSIFIED",
    EXIT_CHECK_UNREGISTERED: "CHECK-UNREGISTERED",
    EXIT_CONFIG: "CONFIG",
}


# --------------------------------------------------------------------------------------
# the gate
# --------------------------------------------------------------------------------------
def classify(rows, tokens_doc, findings):
    """Resolve every row to the checks that can actually run it."""
    table = {}
    for entry in tokens_doc.get("tokens", []) or []:
        if not isinstance(entry, dict):
            findings.add(EXIT_CONFIG, f"{TOKENS} has a token entry that is not a mapping")
            continue
        name = (entry.get("token") or "").strip()
        kind = (entry.get("kind") or "").strip()
        if not name:
            findings.add(EXIT_CONFIG, f"{TOKENS} has an entry with no token")
            continue
        if kind not in KINDS:
            findings.add(EXIT_CONFIG,
                         f"{TOKENS} classifies {name!r} as {kind!r}; want one of "
                         f"{', '.join(KINDS)}")
            continue
        if kind == "runnable" and not (entry.get("check") or "").strip():
            findings.add(EXIT_CONFIG, f"{TOKENS} says {name!r} is runnable but names no check")
            continue
        table[name] = entry

    unresolved = set()
    for rid, row in rows.items():
        row["checks"] = []
        row["symbols"] = []
        row["unlanded"] = []
        row["unresolved"] = []
        for tok in row["tokens"]:
            entry = table.get(tok)
            if entry is None:
                unresolved.add(tok)
                row["unresolved"].append(tok)
                continue
            kind = entry["kind"]
            if kind == "runnable":
                row["checks"].append((entry.get("check") or "").strip())
            elif kind == "not-a-check":
                row["symbols"].append(tok)
            else:
                row["unlanded"].append(tok)
    for tok in sorted(unresolved):
        where = ", ".join(sorted(r for r in rows if tok in rows[r]["tokens"]))
        findings.add(EXIT_TOKEN_UNCLASSIFIED,
                     f"token {tok!r} (rows {where}) is in the plan and not in {TOKENS}; the gate "
                     f"will not guess which bucket it belongs in")
    return table


def row_bucket(row):
    """runnable | unenforced | symbol-only, in that order of precedence."""
    if row["checks"]:
        return "runnable"
    if row["declared_unenforced"] or row["not_landed"] or row["unlanded"]:
        return "unenforced"
    if row["symbols"]:
        return "symbol-only"
    return "unenforced"


def index_modes(root):
    """Tracked path -> the mode git will hand CI, or {} outside a work tree.

    The working-tree bit is not the thing that lands. A checkout with a permissive umask, or a
    filesystem that drops the bit, can show 755 locally while the index carries 644 - and CI, which
    reads the index, refuses it. On 2026-12-22 a new check landed 100644 and failed a run at
    CHK-CHECKS-EXECUTABLE while this gate passed the same tree, so the gate reads the index first
    and falls back to the filesystem only for a file git does not track.
    """
    if not (root / ".git").exists():
        return {}
    try:
        out = subprocess.run(["git", "-C", str(root), "ls-files", "-s"],
                             capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return {}
    if out.returncode != 0:
        return {}
    modes = {}
    for line in out.stdout.splitlines():
        parts = line.split(None, 3)
        if len(parts) == 4:
            modes[parts[3]] = parts[0]
    return modes


def gate(rows, registry, tokens_doc, root, lock, findings, rules_sha):
    reg_checks = {c["id"]: c for c in registry.get("checks", []) or []}
    modes = index_modes(root)

    classify(rows, tokens_doc, findings)

    # 19: a row whose token resolves to a check id that is not in the registry. tokens.yml
    # alone does not make a row enforced: without this, one line in tokens.yml naming a check
    # that was never written would count as coverage, which is the failure mode this gate
    # exists to prevent.
    for rid, row in sorted(rows.items()):
        unknown = [c for c in row["checks"] if c not in reg_checks]
        if unknown:
            row["checks"] = [c for c in row["checks"] if c in reg_checks]
            row["unregistered"] = unknown
            findings.add(EXIT_CHECK_UNREGISTERED,
                         f"row {rid} (line {row['line']}) is enforced by "
                         f"{', '.join(unknown)}, which {REGISTRY} does not define: a tokens.yml "
                         f"line alone does not make a row enforced")

    served = set()
    buckets = {"runnable": 0, "unenforced": 0, "symbol-only": 0}
    for rid, row in sorted(rows.items()):
        bucket = row_bucket(row)
        row["bucket"] = bucket
        buckets[bucket] += 1
        served.update(row["checks"])
        if (bucket == "unenforced" and not row["declared_unenforced"] and not row["unlanded"]
                and not row["unresolved"] and not row.get("unregistered")):
            # A row whose tokens are unclassified is not "without a check": the gate cannot
            # tell yet. TOKEN_UNCLASSIFIED is the finding that belongs to it.
            # a `check:` row with no tokens at all: nothing to run, nothing declared
            findings.add(EXIT_RULE_WITHOUT_CHECK,
                         f"row {rid} (line {row['line']}) names no check and is not declared "
                         f"UNENFORCED: {row['enforcement'][:80]!r}")

    # 11: a registered check that serves no row and is not the gate's own machinery
    for cid, entry in sorted(reg_checks.items()):
        serves = (entry.get("serves") or "plan").strip()
        if serves not in ("plan", "gate", "repo"):
            findings.add(EXIT_CONFIG,
                         f"check {cid} serves {serves!r}; want plan, gate or repo")
            continue
        if serves in ("gate", "repo"):
            continue
        if cid not in served:
            findings.add(EXIT_CHECK_ORPHANED,
                         f"check {cid} is registered to serve the plan and no row resolves to it")

    # 12: a registered check that nothing invokes
    for cid, entry in sorted(reg_checks.items()):
        command = (entry.get("command") or "").strip()
        if not command:
            findings.add(EXIT_CHECK_NOT_INVOKED, f"check {cid} has no command")
            continue
        if not (root / command).is_file():
            findings.add(EXIT_CONFIG, f"check {cid} runs {command}, which is not a file")
            continue
        tracked = modes.get(command)
        if tracked is not None:
            runnable = tracked == "100755"
            where = f"the index records mode {tracked}"
        else:
            runnable = os.access(root / command, os.X_OK)
            where = "the file is not executable"
        if not runnable:
            findings.add(EXIT_CHECK_NOT_EXECUTABLE,
                         f"check {cid} runs {command}, which cannot be executed: {where}, so CI "
                         f"refuses it at CHK-CHECKS-EXECUTABLE and a lane cannot run it")
            continue
        invokers = entry.get("invoked_by") or []
        if isinstance(invokers, str):
            invokers = [invokers]
        if not invokers:
            findings.add(EXIT_CHECK_NOT_INVOKED,
                         f"check {cid} is registered but invoked_by is empty")
            continue
        for inv in invokers:
            if not isinstance(inv, dict):
                findings.add(EXIT_CHECK_NOT_INVOKED,
                             f"check {cid} has an invoked_by entry that is not a mapping")
                continue
            kind = (inv.get("kind") or "").strip()
            name = (inv.get("name") or "").strip()
            rel = (inv.get("file") or "").strip()
            marker = (inv.get("marker") or "").strip()
            label = f"{kind}:{name}" if name else kind
            if not rel or not marker:
                findings.add(EXIT_CHECK_NOT_INVOKED,
                             f"check {cid} invoked_by {label or '(unnamed)'} needs both file "
                             f"and marker")
                continue
            target = root / rel
            if not target.is_file():
                findings.add(EXIT_CHECK_NOT_INVOKED,
                             f"check {cid} says {label} invokes it, but {rel} does not exist")
                continue
            if marker not in target.read_text(encoding="utf-8", errors="replace"):
                findings.add(EXIT_CHECK_NOT_INVOKED,
                             f"check {cid} says {label} invokes it, but {rel} never mentions "
                             f"{marker!r}")

    # 13: what moved since the lock
    recorded = (lock.get("rules_sha") or "").strip()
    if not recorded:
        findings.add(EXIT_CONFIG, f"{LOCK} has no rules_sha; run checks/coverage.py --update-lock")
    elif recorded != rules_sha:
        findings.add(EXIT_DRIFT,
                     f"the plan's content hashes to {rules_sha} and {LOCK} records {recorded}; "
                     f"run checks/coverage.py --update-lock in this change")
    plan_sha = (lock.get("plan_sha") or "").strip()
    pinned = COMMIT_IN_URL.search(lock.get("rules_url") or "")
    if pinned and plan_sha != pinned.group(1):
        findings.add(EXIT_DRIFT,
                     f"{LOCK} records plan_sha {plan_sha!r}, the source URL pins "
                     f"{pinned.group(1)}")

    locked_rows = lock.get("rows") or {}
    locked_checks = lock.get("checks") or {}
    if not isinstance(locked_rows, dict) or not isinstance(locked_checks, dict):
        findings.add(EXIT_CONFIG, f"{LOCK} has a malformed rows/checks block")
        return buckets, served

    for rid, row in sorted(rows.items()):
        want = digest(row["text"])
        have = (locked_rows.get(rid) or {}).get("text_sha") if isinstance(
            locked_rows.get(rid), dict) else None
        if have is None:
            findings.add(EXIT_DRIFT,
                         f"row {rid} is in the plan but not in {LOCK}; run "
                         f"checks/coverage.py --update-lock in this change")
            continue
        if have != want:
            touched = any((root / (reg_checks.get(c) or {}).get("command", "")).is_file()
                          and locked_checks.get(c) != file_digest(
                              root / reg_checks[c]["command"])
                          for c in row["checks"] if c in reg_checks)
            extra = "" if touched else ("; none of its checks changed, and a rule and the "
                                        "checks that enforce it are reviewed together")
            findings.add(EXIT_DRIFT, f"row {rid} changed since {LOCK}{extra}")
    for rid in sorted(locked_rows):
        if rid not in rows:
            findings.add(EXIT_DRIFT, f"{LOCK} records row {rid}, which the plan no longer contains")

    for cid, entry in sorted(reg_checks.items()):
        command = (entry.get("command") or "").strip()
        if not command or not (root / command).is_file():
            continue
        if cid not in locked_checks:
            findings.add(EXIT_DRIFT,
                         f"check {cid} is in {REGISTRY} but not in {LOCK}; run "
                         f"checks/coverage.py --update-lock in this change")
        elif locked_checks[cid] != file_digest(root / command):
            findings.add(EXIT_DRIFT, f"check {cid} changed since {LOCK}")
    for cid in sorted(locked_checks):
        if cid not in reg_checks:
            findings.add(EXIT_DRIFT,
                         f"{LOCK} records check {cid}, which {REGISTRY} no longer defines")
    return buckets, served


def run_epoch_check(root, findings, args):
    """Run the epoch/probe check and fold its verdict in, so one command covers everything."""
    path = root / EPOCH_CHECK
    if not path.is_file():
        findings.add(EXIT_CONFIG, f"{EPOCH_CHECK} is missing")
        return
    cmd = [sys.executable, str(path), "--root", str(root),
           "--probe-window-minutes", str(args.probe_window_minutes)]
    if args.rules_file:
        # The epoch check judges answers against the plan; when the gate was pointed at a
        # different plan, the check has to read the same one, or the two disagree about what
        # is current and the gate fails on its own override.
        cmd += ["--rules-file", str(args.rules_file)]
    if args.now:
        cmd += ["--now", args.now]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    code = {0: EXIT_OK, 14: EXIT_RULES_STALE, 15: EXIT_PROBE_UNANSWERED,
            16: EXIT_PROBE_STALE, 18: EXIT_PROBE_SUPERSEDED}.get(proc.returncode,
                                                                    EXIT_CONFIG)
    for line in (proc.stdout + proc.stderr).splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("FAIL ") and code != EXIT_OK:
            findings.add_raw(code, line)
        elif line.startswith("NOTE "):
            findings.note(line)
        elif code == EXIT_CONFIG:
            findings.add_raw(EXIT_CONFIG, line)


def write_unenforced(root, rows, buckets, total):
    runnable = buckets["runnable"]
    lines = []
    declared = [r for r in sorted(rows) if rows[r]["declared_unenforced"]]
    annotated = [r for r in sorted(rows) if rows[r]["not_landed"]]
    unlanded = [r for r in sorted(rows)
                if rows[r]["bucket"] == "unenforced" and r not in declared and r not in annotated]
    symbolic = [r for r in sorted(rows) if rows[r]["bucket"] == "symbol-only"]
    body = [
        "# Rules with no mechanical check",
        "",
        f"coverage: {runnable}/{total} rows of the plan are enforced by a check that exists in "
        f"this repository and that a workflow runs.",
        "",
        f"{len(declared) + len(annotated) + len(unlanded)} rows are unenforced: "
        f"{len(declared)} the plan declares UNENFORCED, {len(annotated)} name a check the plan "
        f"marks as not landed, {len(unlanded)} name a check that does not exist here.",
        f"{len(symbolic)} more rows name a field, function or symbol instead of a check.",
        "",
        "## Unenforced",
        "",
    ]
    for rid in declared + annotated + unlanded:
        row = rows[rid]
        why = ("the plan marks it UNENFORCED" if row["declared_unenforced"]
               else "the plan marks the check as not landed" if row["not_landed"]
               else "the named check is not landed in this repository: "
                    + ", ".join(row["unlanded"]))
        body.append(f"- `{rid}` {row['text']}: {why}")
    body += ["", "## Enforced by a symbol, not a check", ""]
    for rid in symbolic:
        body.append(f"- `{rid}` {rows[rid]['text']}: names "
                    + ", ".join(f"`{s}`" for s in rows[rid]["symbols"]))
    if not symbolic:
        body.append("(none)")
    body.append("")
    (root / UNENFORCED).write_text("\n".join(body), encoding="utf-8")
    return len(declared) + len(annotated) + len(unlanded), len(symbolic)


def write_lock(root, rows, reg_checks, lock, rules_sha):
    pinned = COMMIT_IN_URL.search(lock.get("rules_url") or "")
    was = (lock.get("rules_sha") or "").strip()
    history = []
    for e in ([was] if was and was != rules_sha else []) + list(lock.get("epochs") or []):
        e = str(e).strip()
        if e and e != rules_sha and e not in history:
            history.append(e)
    out = [
        "# checks/rules.lock - what the gate last agreed with.",
        "#",
        "# rules_url is the plan's RULES.md, pinned by commit SHA. Repoint it here, in one line,",
        "# when the plan publishes a new revision; a branch name is refused on purpose.",
        f"rules_url: {lock.get('rules_url', '')}",
        f"plan_sha: {pinned.group(1) if pinned else 'none'}",
        f"rules_sha: {rules_sha}",
        "# epochs this lock has been through, newest first. A unit whose latest claim cites one of",
        "# them was judged when it was made; see checks/check_context_epoch.py.",
        f"epochs: [{', '.join(history)}]",
        "",
        "# row id -> the rule text's hash and the checks that can enforce it today",
        "rows:",
    ]
    for rid, row in sorted(rows.items()):
        out.append(f"  {rid}:")
        out.append(f"    text_sha: {digest(row['text'])}")
        out.append(f"    checks: [{', '.join(sorted(set(row['checks'])))}]")
    out += ["", "# check id -> sha256 of the check file", "checks:"]
    for cid, entry in sorted(reg_checks.items()):
        command = (entry.get("command") or "").strip()
        if command and (root / command).is_file():
            out.append(f"  {cid}: {file_digest(root / command)}")
    out.append("")
    (root / LOCK).write_text("\n".join(out), encoding="utf-8")


# --------------------------------------------------------------------------------------
# the lane bar
# --------------------------------------------------------------------------------------
def load_lane_manifest(path):
    """A lane manifest: a `lane:` name, one `rows:` list of plan row ids, an optional `gaps:` list.

    Strict on purpose. An unknown key, an item that is not a row id, or a second list would all
    be read as a claim by whoever wrote them and by nobody else, so each is a named refusal with
    the file's own name in it. `gaps:` is the one optional key: a step whose reliance the plan
    does not name is written down there rather than guessed into `rows:`. Returns
    (manifest, problems); manifest is None when there is no file to judge.
    """
    if not path.is_file():
        return None, [(EXIT_LANE_MANIFEST_MISSING,
                       f"{path} does not exist: a lane that declares no rows makes no claim about "
                       f"what it relies on, so there is nothing to admit it on")]
    try:
        doc = parse_yaml(path.read_text(encoding="utf-8", errors="replace"), str(path))
    except YamlError as exc:
        return None, [(EXIT_LANE_MANIFEST_MALFORMED, str(exc))]
    if not isinstance(doc, dict) or not doc:
        return None, [(EXIT_LANE_MANIFEST_EMPTY,
                       f"{path} declares nothing: a manifest is `lane:` and a non-empty `rows:` "
                       f"list")]

    problems = []
    unknown = sorted(k for k in doc if k not in LANE_KEYS)
    if unknown:
        problems.append((EXIT_LANE_MANIFEST_MALFORMED,
                         f"{path} has key(s) {', '.join(unknown)}; a manifest is exactly `lane:` "
                         f"and `rows:` and nothing else, so a key nothing reads cannot look like "
                         f"part of the claim"))

    lane = doc.get("lane")
    if not isinstance(lane, str) or not lane.strip():
        problems.append((EXIT_LANE_MANIFEST_MALFORMED,
                         f"{path} names no lane: a manifest that does not say which lane it "
                         f"admits cannot be attributed to one"))
        lane = ""

    declared = doc.get("rows")
    if declared is None:
        problems.append((EXIT_LANE_MANIFEST_MALFORMED,
                         f"{path} has no `rows:` list; a manifest with no rows is not a claim"))
        return {"lane": lane.strip(), "rows": [], "path": path}, problems
    if isinstance(declared, str):
        declared = [] if not declared.strip() else [declared]
    if not isinstance(declared, list):
        problems.append((EXIT_LANE_MANIFEST_MALFORMED, f"{path} `rows:` is not a list"))
        return {"lane": lane.strip(), "rows": [], "path": path}, problems

    out = []
    for item in declared:
        if not isinstance(item, str) or not item.strip():
            problems.append((EXIT_LANE_MANIFEST_MALFORMED,
                             f"{path} `rows:` has an item that is not a row id: {item!r}"))
            continue
        rid = item.strip()
        if not ROW_ID.match(rid):
            problems.append((EXIT_LANE_MANIFEST_MALFORMED,
                             f"{path} `rows:` item {rid!r} is not a row id (want something like "
                             f"A1)"))
            continue
        out.append(rid)
    if not out and not problems:
        problems.append((EXIT_LANE_MANIFEST_EMPTY,
                         f"{path} declares an empty `rows:` list; an empty manifest would admit a "
                         f"lane on no claim at all"))

    # `gaps:` is where a step whose reliance the plan does not name is written down instead of
    # being guessed into `rows:`. Absent means the manifest claims every step's reliance is a
    # declared row; an empty list says the same thing out loud.
    declared_gaps = doc.get("gaps")
    if declared_gaps is None:
        declared_gaps = []
    elif isinstance(declared_gaps, str):
        declared_gaps = [] if not declared_gaps.strip() else [declared_gaps]
    elif not isinstance(declared_gaps, list):
        problems.append((EXIT_LANE_MANIFEST_MALFORMED, f"{path} `gaps:` is not a list"))
        declared_gaps = []
    gaps = []
    for item in declared_gaps:
        if not isinstance(item, str) or not item.strip():
            problems.append((EXIT_LANE_MANIFEST_MALFORMED,
                             f"{path} `gaps:` has an item that is not a sentence naming the step "
                             f"and what is missing: {item!r}"))
            continue
        gaps.append(item.strip())
    return {"lane": lane.strip(), "rows": out, "gaps": gaps, "path": path}, problems


def lane_reason(row):
    """Why a row is not in the runnable bucket, in the plan's own terms."""
    if row["declared_unenforced"]:
        return "the plan declares it UNENFORCED"
    if row["not_landed"]:
        return "the plan marks the check it names as not landed"
    if row["unlanded"]:
        return ("the check it names is not landed in this repository: "
                + ", ".join(row["unlanded"]))
    if row["unresolved"]:
        return (f"the name in its Enforcement cell is not classified in {TOKENS}: "
                + ", ".join(row["unresolved"]))
    if row.get("unregistered"):
        return (f"it names {', '.join(row['unregistered'])}, which {REGISTRY} does not define")
    if row["symbols"]:
        return ("it names " + ", ".join(f"`{s}`" for s in row["symbols"])
                + ", a field, function or symbol rather than a check")
    return "no landed, invoked check enforces it"


def append_step_summary(lines):
    """Put the lane verdict where the run's reader looks, when there is a run."""
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if not path:
        return
    try:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
    except OSError as exc:
        print(f"NOTE COVERAGE-LANE could not write the step summary {path}: {exc}")


def lane_bar(root, args, rows, findings):
    """Admit one lane on the rows it declares, or refuse it with the rows named."""
    sys.stdout.flush()  # the gate's numbers are already on stdout; keep the verdict after them
    raw_path = Path(args.lane)
    path = raw_path if raw_path.is_absolute() else (root / raw_path)
    manifest, problems = load_lane_manifest(path)
    summary = []

    # The gate's own findings come before any lane judgement: a lane admitted on a number the
    # gate could not produce is admitted on nothing. This is not waivable.
    if findings.items:
        for code, reason, raw_line in findings.items:
            problems.append((EXIT_LANE_GATE_UNSOUND,
                             f"the gate reports {TITLES[code]}: {raw_line or reason}"))
        problems.append((EXIT_LANE_GATE_UNSOUND,
                         f"the gate has {len(findings.items)} finding(s), so no lane is admitted "
                         f"on its numbers; fix the gate first"))

    unenforced_ids = []
    if manifest is not None:
        declared = manifest["rows"]
        seen, dups = set(), []
        for rid in declared:
            if rid in seen and rid not in dups:
                dups.append(rid)
            seen.add(rid)
        for rid in dups:
            problems.append((EXIT_LANE_ROW_DUPLICATE,
                             f"row {rid} is declared more than once; a duplicate is a count "
                             f"dressed up as a claim"))
        for rid in dict.fromkeys(declared):
            if rid not in rows:
                problems.append((EXIT_LANE_ROW_UNKNOWN,
                                 f"row {rid} is not in the plan, so nothing can enforce it"))
                continue
            row = rows[rid]
            if row["bucket"] != "runnable":
                unenforced_ids.append(rid)
                problems.append((EXIT_LANE_ROW_UNENFORCED,
                                 f"row {rid} is not enforced: {lane_reason(row)}. Its rule: "
                                 f"{row['text']}"))
        # A declared gap is a row that does not exist yet. It is not waivable: the override starts
        # a lane on rows that are written down and not enforced, not on rows nobody has written.
        for gap in manifest.get("gaps", []):
            problems.append((EXIT_LANE_STEP_GAP,
                             f"lane {manifest['lane']} declares a step whose plan row is missing: "
                             f"{gap}"))

    waived = [msg for code, msg in problems if code == EXIT_LANE_ROW_UNENFORCED]
    blocking = [(code, msg) for code, msg in problems if code != EXIT_LANE_ROW_UNENFORCED]

    if not problems:
        print(f"lane:     {manifest['lane']} ({args.lane})")
        print(f"rows:     {len(manifest['rows'])} declared, all enforced by a landed, invoked check")
        if not manifest["gaps"]:
            print("gaps:     none declared, so every step's reliance is a row above")
        print(f"PASS COVERAGE-LANE lane={manifest['lane']} admitted: every row it declares is "
              f"enforced")
        summary = [f"## Lane admission: {manifest['lane']}", "",
                   f"ADMITTED. {len(manifest['rows'])} declared rows, all enforced by a landed, "
                   f"invoked check: " + ", ".join(manifest["rows"])]
        append_step_summary(summary)
        return EXIT_OK

    if blocking:
        for code, msg in problems:
            print(f"FATAL COVERAGE-LANE {LANE_TITLES[code]} {msg}", file=sys.stderr)
        if waived:
            print(f"NOTE COVERAGE-LANE --allow-pre-rules waives LANE-ROW-UNENFORCED only; "
                  f"{len(blocking)} other refusal(s) stand and the override cannot admit this lane",
                  file=sys.stderr)
        code = next(c for c in LANE_ORDER if c in {c for c, _ in problems})
        summary = [f"## Lane admission: {manifest['lane'] if manifest else args.lane}", "",
                   f"REFUSED ({LANE_TITLES[code]})."] + [f"- {m}" for _, m in problems]
        append_step_summary(summary)
        print(f"FAIL COVERAGE-LANE lane={manifest['lane'] if manifest else args.lane} refused "
              f"({LANE_TITLES[code]})", file=sys.stderr)
        return code

    # Only unenforced rows stand. That is the one condition the override exists for, and it is
    # admitted only when the run can say who set it and why.
    reason = (args.allow_pre_rules_reason or "").strip()
    if not args.allow_pre_rules:
        for code, msg in problems:
            print(f"FATAL COVERAGE-LANE {LANE_TITLES[code]} {msg}", file=sys.stderr)
        print(f"FAIL COVERAGE-LANE lane={manifest['lane']} refused (LANE-ROW-UNENFORCED)",
              file=sys.stderr)
        append_step_summary([f"## Lane admission: {manifest['lane']}", "",
                             "REFUSED (LANE-ROW-UNENFORCED)."]
                            + [f"- {m}" for m in waived])
        return EXIT_LANE_ROW_UNENFORCED
    if not reason:
        print(f"FATAL COVERAGE-LANE {LANE_TITLES[EXIT_LANE_OVERRIDE_UNATTRIBUTED]} "
              f"--allow-pre-rules was set with no reason; an override nobody signed is the switch "
              f"this bar replaces. Pass --allow-pre-rules-reason with who is taking the lane past "
              f"its rows and why", file=sys.stderr)
        print(f"FAIL COVERAGE-LANE lane={manifest['lane']} refused "
              f"(LANE-OVERRIDE-UNATTRIBUTED)", file=sys.stderr)
        append_step_summary([f"## Lane admission: {manifest['lane']}", "",
                             "REFUSED (LANE-OVERRIDE-UNATTRIBUTED): the override had no reason."])
        return EXIT_LANE_OVERRIDE_UNATTRIBUTED

    actor = os.environ.get("GITHUB_ACTOR") or "unknown"
    run = os.environ.get("GITHUB_RUN_ID") or "unknown"
    attempt = os.environ.get("GITHUB_RUN_ATTEMPT") or "unknown"
    # The flag's value and the reason go into the stamp itself, so the run's own log says what it
    # went past and why, without anyone having to read what a variable held that day.
    stamp = (f"PRE-RULES lane={manifest['lane']} actor={actor} run={run} attempt={attempt} "
             f"reason={reason!r} rows_past={len(waived)} allow_pre_rules=on")
    print(stamp)
    for msg in waived:
        print(f"PRE-RULES {msg}")
    print(f"WARN COVERAGE-LANE lane={manifest['lane']} admitted PRE-RULES past "
          f"{len(unenforced_ids)} unenforced row(s): " + ", ".join(unenforced_ids))
    append_step_summary([f"## Lane admission: {manifest['lane']}", "",
                         f"**PRE-RULES.** This run went past {len(waived)} unenforced row(s) "
                         f"with an override by {actor} (run {run}, attempt {attempt}): "
                         f"{reason}", ""] + [f"- {m}" for m in waived])
    return EXIT_OK


def main(argv):
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("--root", default=None)
    ap.add_argument("--rules-file", default=None)
    ap.add_argument("--update-lock", action="store_true")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--min-coverage", type=float, default=None)
    ap.add_argument("--lane", default=None)
    ap.add_argument("--allow-pre-rules", action="store_true")
    ap.add_argument("--allow-pre-rules-reason", default=None)
    ap.add_argument("--now", default=None)
    ap.add_argument("--probe-window-minutes", type=int, default=60)
    ap.add_argument("-h", "--help", action="store_true")
    args, unknown = ap.parse_known_args(argv)
    if args.help:
        print(__doc__)
        return EXIT_OK
    if unknown:
        print(f"FATAL COVERAGE-ARGS unknown argument(s): {' '.join(unknown)}", file=sys.stderr)
        return EXIT_CONFIG

    if args.allow_pre_rules and args.lane is None:
        print("FATAL COVERAGE-LANE --allow-pre-rules means nothing without --lane",
              file=sys.stderr)
        return EXIT_CONFIG

    if args.lane is not None:
        # Two different bars, kept apart on purpose: the global percentage is not a lane's
        # admission, and a lane manifest is not a way to raise the number.
        if args.update_lock or args.min_coverage is not None:
            print("FATAL COVERAGE-LANE --lane cannot be combined with --update-lock or "
                  "--min-coverage: the lane bar judges one manifest against the runnable rows, "
                  "and the global number is not that judgement", file=sys.stderr)
            return EXIT_CONFIG

    root = Path(args.root).resolve() if args.root else Path(__file__).resolve().parent.parent
    if not (root / "checks").is_dir():
        print(f"FATAL COVERAGE-ROOT {root} has no checks/ directory", file=sys.stderr)
        return EXIT_CONFIG

    lock_path = root / LOCK
    if not lock_path.is_file():
        print(f"FATAL COVERAGE-LOCK {LOCK} is missing", file=sys.stderr)
        return EXIT_CONFIG
    try:
        lock = parse_yaml(lock_path.read_text(encoding="utf-8"), LOCK)
    except YamlError as exc:
        print(f"FATAL COVERAGE-LOCK {exc}", file=sys.stderr)
        return EXIT_CONFIG
    if not isinstance(lock, dict):
        print(f"FATAL COVERAGE-LOCK {LOCK} is not a mapping", file=sys.stderr)
        return EXIT_CONFIG

    try:
        raw, text, source = load_source(lock, root, args.rules_file)
    except SystemExit as exc:
        print(str(exc), file=sys.stderr)
        return EXIT_CONFIG
    rules_sha = hashlib.sha256(raw).hexdigest()

    rows, errors = parse_plan(text, source)
    if errors:
        for err in errors:
            print(f"FATAL COVERAGE-PLAN {err}", file=sys.stderr)
        return EXIT_CONFIG
    if not rows:
        print(f"FATAL COVERAGE-PLAN {source} parsed to zero rows; a gate over zero rules would "
              f"always pass", file=sys.stderr)
        return EXIT_CONFIG

    reg_path = root / REGISTRY
    tok_path = root / TOKENS
    for path in (reg_path, tok_path):
        if not path.is_file():
            print(f"FATAL COVERAGE-INPUT {path.name} is missing", file=sys.stderr)
            return EXIT_CONFIG
    try:
        registry = parse_yaml(reg_path.read_text(encoding="utf-8"), REGISTRY)
        tokens_doc = parse_yaml(tok_path.read_text(encoding="utf-8"), TOKENS)
    except YamlError as exc:
        print(f"FATAL COVERAGE-INPUT {exc}", file=sys.stderr)
        return EXIT_CONFIG
    if not isinstance(registry.get("checks"), list):
        print(f"FATAL COVERAGE-REGISTRY {REGISTRY} has no `checks:` list", file=sys.stderr)
        return EXIT_CONFIG
    if not isinstance(tokens_doc.get("tokens"), list):
        print(f"FATAL COVERAGE-TOKENS {TOKENS} has no `tokens:` list", file=sys.stderr)
        return EXIT_CONFIG

    findings = Findings()
    buckets, served = gate(rows, registry, tokens_doc, root, lock, findings, rules_sha)
    run_epoch_check(root, findings, args)

    total = len(rows)
    count, symbolic = write_unenforced(root, rows, buckets, total)

    if args.update_lock:
        write_lock(root, rows, {c["id"]: c for c in registry.get("checks", [])}, lock, rules_sha)
        if not args.quiet:
            print(f"lock: {LOCK} rewritten from {source}")
        blocking = [c for c in findings.codes() if c != EXIT_DRIFT]
        for code, reason, raw_line in findings.items:
            if code != EXIT_DRIFT:
                print(raw_line or f"FATAL {TITLES[code]} {reason}", file=sys.stderr)
        return blocking[0] if blocking else EXIT_OK

    if not args.quiet:
        print(f"plan:     {total} rows from {source}")
        print(f"          sha {rules_sha}")
        kinds = {}
        for entry in registry.get("checks", []):
            kinds[(entry.get("serves") or "plan").strip()] = kinds.get(
                (entry.get("serves") or "plan").strip(), 0) + 1
        print(f"checks:   {len(registry.get('checks', []))} registered "
              f"({kinds.get('plan', 0)} plan-facing, {kinds.get('gate', 0)} machinery, "
              f"{kinds.get('repo', 0)} repo standards), {len(served)} serve a row")
        print(f"tokens:   {len(tokens_doc.get('tokens', []))} classified")
        print(f"coverage: {buckets['runnable']}/{total} rows enforced by a landed, invoked check")
        print(f"          {buckets['unenforced']} unenforced, {buckets['symbol-only']} name a "
              f"symbol instead of a check")
    for line in findings.notes:
        print(line)

    if args.lane is not None:
        # After the gate's own numbers, so the lane verdict is read next to the coverage it was
        # judged against rather than on its own.
        return lane_bar(root, args, rows, findings)

    if not findings.items:
        if not args.quiet:
            print("PASS: every row is accounted for, every check serves a row or is declared, "
                  "every check is invoked, every claim answers a probe issued after it, nothing "
                  "moved since the lock")
        if args.min_coverage is not None:
            pct = 100.0 * buckets["runnable"] / total if total else 0.0
            if pct < args.min_coverage:
                sys.stdout.flush()
                print(f"FAIL COVERAGE {pct:.1f}% is below the required "
                      f"{args.min_coverage:.1f}% ({buckets['runnable']}/{total} rows)",
                      file=sys.stderr)
                return 1
        return EXIT_OK

    sys.stdout.flush()
    for code, reason, raw_line in findings.items:
        print(raw_line or f"FATAL {TITLES[code]} {reason}", file=sys.stderr)
    failed = ", ".join(f"{TITLES[c]} ({c})" for c in findings.codes())
    print(f"FAIL: {len(findings.items)} finding(s): {failed}", file=sys.stderr)
    return findings.exit_code()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
