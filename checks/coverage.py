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
build nobody reads. Use `--min-coverage N` where the plan's own rule applies ("UNENFORCED
count must reach zero before any lane starts").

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
  checks/coverage.py --now T           treat T as now when judging a pending claim
  checks/coverage.py --help            this text
"""
import argparse
import hashlib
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
EXIT_DRIFT = 13
EXIT_RULES_STALE = 14
EXIT_PROBE_UNANSWERED = 15
EXIT_PROBE_STALE = 16
EXIT_PROBE_SUPERSEDED = 18
EXIT_TOKEN_UNCLASSIFIED = 17
EXIT_CHECK_UNREGISTERED = 19
EXIT_CONFIG = 20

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
                     EXIT_CHECK_NOT_INVOKED, EXIT_DRIFT, EXIT_RULES_STALE,
                     EXIT_PROBE_UNANSWERED, EXIT_PROBE_SUPERSEDED, EXIT_PROBE_STALE):
            if code in codes:
                return code
        return EXIT_OK


TITLES = {
    EXIT_RULE_WITHOUT_CHECK: "RULE-WITHOUT-CHECK",
    EXIT_CHECK_ORPHANED: "CHECK-ORPHANED",
    EXIT_CHECK_NOT_INVOKED: "CHECK-NOT-INVOKED",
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


def gate(rows, registry, tokens_doc, root, lock, findings, rules_sha):
    reg_checks = {c["id"]: c for c in registry.get("checks", []) or []}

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
    out = [
        "# checks/rules.lock - what the gate last agreed with.",
        "#",
        "# rules_url is the plan's RULES.md, pinned by commit SHA. Repoint it here, in one line,",
        "# when the plan publishes a new revision; a branch name is refused on purpose.",
        f"rules_url: {lock.get('rules_url', '')}",
        f"plan_sha: {pinned.group(1) if pinned else 'none'}",
        f"rules_sha: {rules_sha}",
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


def main(argv):
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("--root", default=None)
    ap.add_argument("--rules-file", default=None)
    ap.add_argument("--update-lock", action="store_true")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--min-coverage", type=float, default=None)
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
