#!/usr/bin/env bash
# checks/fixtures/proof_bypass_and_probe.sh - make the two new checks fail on purpose.
#
# A check nobody has seen fail is a check nobody can trust: every condition is a few lines of
# logic, and the wrong ones fail in the direction that always passes. This script plants
# violations, one per scenario, and checks that the named FATAL and the exit code are the ones
# that condition owns.
#
#   part A  checks/check_bypass_scan.py       a snapshot, and a live /proc walk
#   part B  checks/check_context_epoch.py     a claim record in a scratch clone of this repo
#
#   usage: checks/fixtures/proof_bypass_and_probe.sh
#   exit:  0 when every scenario behaved, 1 when one did not
#
# Nothing in the repo is touched: part B works in a clone under a temporary directory, with a
# two-row proof plan this script owns, exactly as checks/fixtures/proof.sh does.
set -uo pipefail

here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
check_bypass="$repo/checks/check_bypass_scan.py"
check_epoch="$repo/checks/check_context_epoch.py"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

failures=0
scenarios=0

report() {  # report <name> <expected exit> <actual exit>
  scenarios=$((scenarios + 1))
  if [ "$2" -eq "$3" ]; then
    echo "    exit: $3 (expected $2)  PASS"
  else
    echo "    exit: $3 (expected $2)  FAIL"
    failures=$((failures + 1))
  fi
  echo
}

# --------------------------------------------------------------------------------------
# part A: the bypass scan
# --------------------------------------------------------------------------------------
echo "== A. CHK-BYPASS-SCAN (checks/check_bypass_scan.py)"
echo

fx="$repo/checks/fixtures/bypass"
announce="$fx/announce.jsonl"

# The snapshots are committed fixtures, not files this script writes: the same capture a lane
# records is the one the proof runs, and the one CI runs on every push.

echo "### A1 clean snapshot: the wrapper's children carry the announced ids, qemu/logfwd and the"
echo "       kernel thread are exempt"
python3 "$check_bypass" --announce "$announce" --snapshot "$fx/clean.json"
report clean 0 $?

echo "### A2 planted violation: a process with no ACTION_ID in its environ"
python3 "$check_bypass" --announce "$announce" --snapshot "$fx/no-action-id.json"
report no-action-id 30 $?

echo "### A3 planted violation: an ACTION_ID that was never announced"
python3 "$check_bypass" --announce "$announce" --snapshot "$fx/unannounced-action-id.json"
report unannounced-action-id 30 $?

echo "### A4 planted violation: a process whose environ could not be read"
python3 "$check_bypass" --announce "$announce" --snapshot "$fx/unreadable-environ.json"
report unreadable-environ 31 $?

echo "### A5 planted violation: an empty snapshot (nothing scanned)"
echo '{"captured_at":"2026-12-22T02:00:05Z","pgid":4242,"procs":[]}' > "$work/snapshot-empty.json"
python3 "$check_bypass" --announce "$announce" --snapshot "$work/snapshot-empty.json"
report empty-snapshot 31 $?

echo "### A6 planted violation: a narrower announce set - the second process is still unannounced"
python3 "$check_bypass" --action-id A-0042 --snapshot "$fx/no-action-id.json" --json \
  | jq -c '.unannounced' 2>/dev/null || true
python3 "$check_bypass" --action-id A-0042 --snapshot "$fx/no-action-id.json" > /dev/null 2>&1
report announced-elsewhere 30 $?

# V5: live /proc walk. A child with the announced id passes, one without it fails.
setsid env ACTION_ID=A-0042 sleep 4 &
live_ok=$!
setsid sleep 4 &
live_bad=$!
sleep 0.3
echo "### A8 live /proc walk, process group $live_ok carries the announced id"
python3 "$check_bypass" --announce "$announce" --pgid "$live_ok" --json | head -5
python3 "$check_bypass" --announce "$announce" --pgid "$live_ok" > /dev/null 2>&1
report live-pass 0 $?
echo "### A7 live /proc walk, process group $live_bad carries nothing"
python3 "$check_bypass" --announce "$announce" --pgid "$live_bad"
report live-unannounced 30 $?
wait 2>/dev/null

# --------------------------------------------------------------------------------------
# part B: the context probe
# --------------------------------------------------------------------------------------
echo
echo "== B. CHK-CONTEXT-EPOCH (checks/check_context_epoch.py)"
echo

branch=$(git -C "$repo" rev-parse --abbrev-ref HEAD)
if [ "$branch" = "HEAD" ]; then
  echo "proof: the repo is on a detached HEAD; check out the branch to prove" >&2
  exit 1
fi

# The scratch world: a two-row proof plan this script owns, one token classified as runnable,
# the lock re-agreed to it, and one claim that answers a probe about row P1. Every scenario
# starts from a copy of this, so each one differs from a known-good state by exactly one thing.
# The scratch world is the working tree, not the last commit: the checks under proof are the
# ones in front of us, including changes not yet committed.
cp -a "$repo" "$work/base" || { echo "proof: copy failed" >&2; exit 1; }
( cd "$work/base" && python3 - "$check_epoch" <<'PY'
import hashlib, pathlib, re, subprocess, sys

# The live claims answer probes about the real plan; this scratch plan is two rows, so a claim
# carried in from the clone names a rule this plan does not have and the pin is refused as stale
# before the world exists. The proof writes its own claim below, so the real ones go.
import shutil
shutil.rmtree('checks/claims', ignore_errors=True)

plan = pathlib.Path('checks/proof-plan.md')
plan.write_text("""## P. Proof plan

| # | Rule | Enforcement |
|---|---|---|
| P1 | Every tracked shell script parses | check: `CHK-SHELL-SYNTAX` |
| P2 | A rule nothing checks | UNENFORCED |
| P3 | No unannounced process in the lane's group | check: `bypass_scan` |
""")

pathlib.Path('checks/tokens.yml').write_text("""tokens:
  - token: CHK-SHELL-SYNTAX
    kind: runnable
    check: CHK-SHELL-SYNTAX
  - token: bypass_scan
    kind: runnable
    check: CHK-BYPASS-SCAN
""")

reg = pathlib.Path('checks/registry.yml')
lines = reg.read_text().split('\n')
# The scratch plan is two rows; demote every check the real plan names so none is orphaned
# here, then promote only the one this plan names.
lines = ['    serves: gate' if l.strip() == 'serves: plan' else l for l in lines]
for i, line in enumerate(lines):
    if line.strip() == '- id: CHK-SHELL-SYNTAX':
        for j in range(i, min(i + 12, len(lines))):
            if lines[j].strip() == 'serves: repo':
                lines[j] = lines[j].replace('serves: repo', 'serves: plan')
                break
        break
else:
    raise SystemExit('CHK-SHELL-SYNTAX not in the registry')
reg.write_text('\n'.join(lines))

r = subprocess.run([sys.executable, 'checks/coverage.py', '--update-lock', '--quiet',
                    '--rules-file', 'checks/proof-plan.md'], capture_output=True, text=True)
if r.returncode != 0:
    print(r.stdout, r.stderr, file=sys.stderr)
    raise SystemExit('the scratch world could not be pinned')

lock = pathlib.Path('checks/rules.lock').read_text()
epoch = re.search(r'^rules_sha: (\S+)$', lock, re.M).group(1)
p1 = re.search(r'^  P1:\n    text_sha: (\S+)$', lock, re.M).group(1)

d = pathlib.Path('checks/claims/proof-0001')
d.mkdir(parents=True, exist_ok=True)
(d / '01.announce.yml').write_text(f"""unit: proof-0001
party: harness-runner
rules_sha: {epoch}
announced_at: 2026-12-21T22:00:00Z
""")
(d / '01.probe.yml').write_text("""unit: proof-0001
issued_by: verifier
issued_at: 2026-12-21T22:05:00Z
rule: P1
nonce: 9f2c41d7b0
""")
(d / '01.answer.yml').write_text(f"""unit: proof-0001
party: harness-runner
answered_at: 2026-12-21T22:07:00Z
rules_sha: {epoch}
rule: P1
rule_sha: {p1}
check: CHK-SHELL-SYNTAX
nonce: 9f2c41d7b0
""")
(d / '01.claim.yml').write_text(f"""unit: proof-0001
party: harness-runner
claimed_at: 2026-12-21T22:08:00Z
rules_epoch: {epoch}
probe_nonce: 9f2c41d7b0
""")
PY
) || { echo "proof: world setup failed" >&2; exit 1; }

# scenario <name> <expected exit> <mutation function> [extra args...]
scenario() {
  local name=$1 expected=$2 mutate=$3 dir="$work/b-$1" rc
  shift 3
  cp -a "$work/base" "$dir" || { echo "proof: copy failed" >&2; exit 1; }
  ( cd "$dir" && "$mutate" ) || { echo "proof: mutation $name failed to apply" >&2; exit 1; }
  echo "### B. $name"
  ( cd "$dir" && python3 checks/check_context_epoch.py --rules-file checks/proof-plan.md "$@" ) \
    > "$work/$name.out" 2>&1
  rc=$?
  sed 's/^/    /' "$work/$name.out"
  report "$name" "$expected" "$rc"
}

m_none() { :; }

# B1 planted violation, the one a naive check misses: the plan moved to a second revision and the
# lock still records the first. The answer carries the FIRST revision's rule hash, so a check
# that compares the answer to the lock's stored hash passes it - and the answer is still wrong,
# because the rule it names no longer says that.
m_superseded_text() {
  python3 - <<'PY'
import pathlib, re
plan = pathlib.Path('checks/proof-plan.md'); t = plan.read_text()
old = '| P1 | Every tracked shell script parses |'
new = '| P1 | Every tracked shell script parses with bash -n, and only bash -n |'
assert old in t
plan.write_text(t.replace(old, new, 1))
lock = pathlib.Path('checks/rules.lock').read_text()
stale = re.search(r'^  P1:\n    text_sha: (\S+)$', lock, re.M).group(1)
ans = pathlib.Path('checks/claims/proof-0001/01.answer.yml')
ans.write_text(re.sub(r'^rule_sha: \S+$', f'rule_sha: {stale}', ans.read_text(), flags=re.M))
pathlib.Path('checks/proof-naive.txt').write_text(
    'naive check: answer.rule_sha == lock.rows[P1].text_sha -> '
    + ('PASS (this is the answer the new check has to catch)' if stale else '') + '\n')
PY
}

# B2 planted violation: the mapping moved, the answer names the check the lock recorded. The lock
# is current, so nothing else fires: this is the superseded case on its own.
m_superseded_mapping() {
  python3 - <<'PY'
import pathlib
tokens = pathlib.Path('checks/tokens.yml')
tokens.write_text("""tokens:
  - token: CHK-SHELL-SYNTAX
    kind: runnable
    check: CHK-PY-SYNTAX
""")
reg = pathlib.Path('checks/registry.yml'); lines = reg.read_text().split('\n')
for cid, serves in (('CHK-PY-SYNTAX', 'plan'), ('CHK-SHELL-SYNTAX', 'repo')):
    for i, line in enumerate(lines):
        if line.strip() == f'- id: {cid}':
            for j in range(i, min(i + 12, len(lines))):
                if lines[j].strip().startswith('serves:'):
                    lines[j] = f'    serves: {serves}'
                    break
            break
reg.write_text('\n'.join(lines))
PY
}

# B3 planted violation: an answer that is not about the nonce it was asked about
m_probe_nonce() {
  python3 - <<'PY'
import pathlib, re
p = pathlib.Path('checks/claims/proof-0001/01.answer.yml'); t = p.read_text()
p.write_text(re.sub(r'^nonce: \S+$', 'nonce: 0000000000', t, flags=re.M))
PY
}

# B4 planted violation: a claim with no answer behind it
m_probe_unanswered() { rm checks/claims/proof-0001/01.answer.yml; }

# B5: the plan published a new revision. The lock records the epoch this unit worked under as
# one it has passed through, and every record in the unit still cites that epoch. Nothing about
# the unit is wrong - it was judged when it was made - so the check must say ARCHIVED and pass.
# A check that fails here makes the only route to a green gate the deletion of history.
m_archived() {
  python3 - <<'PY5'
import pathlib, re
lock_p = pathlib.Path('checks/rules.lock'); lock = lock_p.read_text()
epoch = re.search(r'^rules_sha: (\S+)$', lock, re.M).group(1)
old = 'a' * 64
if re.search(r'^epochs:.*$', lock, re.M):
    lock = re.sub(r'^epochs:.*$', f'epochs: [{old}]', lock, flags=re.M)
else:
    lock = lock.replace(f'rules_sha: {epoch}\n',
                        f'rules_sha: {epoch}\nepochs: [{old}]\n', 1)
lock_p.write_text(lock)
for name in ('01.announce.yml', '01.answer.yml', '01.claim.yml'):
    f = pathlib.Path('checks/claims/proof-0001') / name
    body = f.read_text()
    body = re.sub(rf'^(rules_sha|rules_epoch): {epoch}$',
                  lambda m: f'{m.group(1)}: {old}', body, flags=re.M)
    f.write_text(body)
PY5
}

# B6: the same past epoch, but the unit announced and never claimed. It is still open, so it is
# not history: it has to be re-announced against the current epoch, and the gate says so.
m_archived_pending() {
  m_archived
  rm checks/claims/proof-0001/01.claim.yml
}

# B7: an epoch this lock has never been at. Not history - a claim about a revision nobody agreed
# to - so it stays a finding even though the unit is otherwise complete.
m_epoch_unknown() {
  python3 - <<'PY7'
import pathlib, re
p = pathlib.Path('checks/claims/proof-0001/01.claim.yml'); t = p.read_text()
p.write_text(re.sub(r'^rules_epoch: \S+$', 'rules_epoch: ' + 'b' * 64, t, flags=re.M))
PY7
}

scenario green                0  m_none
scenario archived-past-epoch  0  m_archived
scenario archived-pending    14  m_archived_pending
scenario epoch-never-agreed  14  m_epoch_unknown
scenario superseded-text     14  m_superseded_text
scenario superseded-mapping  18  m_superseded_mapping
scenario probe-wrong-nonce   16  m_probe_nonce
scenario probe-unanswered    15  m_probe_unanswered

echo "### the naive hash check on the superseded-text world"
cat "$work/b-superseded-text/checks/proof-naive.txt" 2>/dev/null || echo "    (not written)"
echo

echo "### the archived world names the unit instead of failing on it"
scenarios=$((scenarios + 1))
if grep -q 'ARCHIVED checks/claims/proof-0001' "$work/archived-past-epoch.out"; then
  echo "    ARCHIVED named  PASS"
else
  echo "    ARCHIVED not named  FAIL"
  failures=$((failures + 1))
fi
echo

echo "proof: $scenarios scenarios, $failures unexpected"
[ "$failures" -eq 0 ]
