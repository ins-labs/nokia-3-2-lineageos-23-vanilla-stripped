#!/usr/bin/env bash
# checks/fixtures/proof.sh - make the gate fail, one condition at a time, and show it passing.
#
# A gate nobody has seen fail is a gate nobody can trust: each condition is a few lines of logic
# and any of them can be wrong in the direction that always passes. This script builds a scratch
# copy of the repo in which the plan is a small table it controls, breaks one thing per
# scenario, runs checks/coverage.py there, and checks that the exit code is the one that
# condition owns.
#
#   usage: checks/fixtures/proof.sh
#   exit:  0 when every scenario behaved, 1 when one did not
#
# Nothing in the repo is touched. The scratch world is not a fixture of the plan: it is a
# three-row table written here, used only to make each condition fire in isolation. The gate
# itself runs against the real plan in CI and in `checks/coverage.py` with no arguments.
set -uo pipefail

here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

branch=$(git -C "$repo" rev-parse --abbrev-ref HEAD)
if [ "$branch" = "HEAD" ]; then
  echo "proof: the repo is on a detached HEAD; check out the branch to prove" >&2
  exit 1
fi

failures=0
scenarios=0

# The scratch world: a three-row plan this script owns, one token classified as runnable, the
# lock re-pinned to it, and one claim that answers a probe about row P1. Every scenario starts
# from a copy of this, so each one differs from a known-good state by exactly one thing.
prepare_world() {
  git clone -q --branch "$branch" "$repo" "$work/base" || { echo "proof: clone failed" >&2; exit 1; }
  ( cd "$work/base" && python3 - <<'PY' ) || { echo "proof: world setup failed" >&2; exit 1; }
import pathlib, re, subprocess, sys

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
""")

pathlib.Path('checks/tokens.yml').write_text("""tokens:
  - token: CHK-SHELL-SYNTAX
    kind: runnable
    check: CHK-SHELL-SYNTAX
""")

reg = pathlib.Path('checks/registry.yml')
lines = reg.read_text().split('\n')
# The scratch plan is two rows, so every check the real plan names would be orphaned here.
# Demote all of them to machinery first, then promote only the one this plan names. Without
# this, adding a plan-facing check to the real registry breaks this proof for no reason.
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
}

# scenario <name> <expected exit> <mutation function> [extra gate args...]
scenario() {
  local name=$1 expected=$2 mutate=$3 dir="$work/$1" rc
  shift 3
  scenarios=$((scenarios + 1))
  cp -a "$work/base" "$dir" || { echo "proof: copy failed" >&2; exit 1; }
  ( cd "$dir" && "$mutate" ) || { echo "proof: mutation $name failed to apply" >&2; exit 1; }
  echo "### $name"
  ( cd "$dir" && python3 checks/coverage.py --rules-file checks/proof-plan.md "$@" ) \
    > "$work/$name.out" 2>&1
  rc=$?
  sed 's/^/    /' "$work/$name.out"
  if [ "$rc" -eq "$expected" ]; then
    echo "    exit: $rc (expected $expected)  PASS"
  else
    echo "    exit: $rc (expected $expected)  FAIL"
    failures=$((failures + 1))
  fi
  echo
}

m_none() { :; }

# 19: a row enforced by a check id that the registry does not define
m_check_unregistered() {
  python3 - <<'PYX'
import pathlib
p = pathlib.Path('checks/tokens.yml'); t = p.read_text()
t = t.replace('    check: CHK-SHELL-SYNTAX', '    check: CHK-GHOST-DOES-NOT-EXIST')
p.write_text(t)
r = pathlib.Path('checks/registry.yml'); lines = r.read_text().split('\n')
for i, line in enumerate(lines):
    if line.strip() == '- id: CHK-SHELL-SYNTAX':
        for j in range(i, min(i + 12, len(lines))):
            if lines[j].strip() == 'serves: plan':
                lines[j] = lines[j].replace('serves: plan', 'serves: repo')
                break
        break
r.write_text('\n'.join(lines))
PYX
}

# 10: a row that names no check and is not declared UNENFORCED
m_rule_without_check() {
  printf '| P3 | A row with an empty enforcement cell | check: |\n' >> checks/proof-plan.md
}

# 11: a registered check that serves the plan and that no row resolves to
m_check_orphaned() {
  python3 - <<'PY'
import pathlib
p = pathlib.Path('checks/registry.yml'); t = p.read_text()
block = """  - id: CHK-ORPHAN-PROBE
    command: checks/check_no_secrets.py
    what: added by the proof; serves the plan and no row names it
    serves: plan
    invoked_by:
      - kind: workflow
        name: rule-enforcement
        file: .github/workflows/rule-enforcement.yml
        marker: checks/check_no_secrets.py

"""
p.write_text(t.replace('\n  - id: CHK-PY-SYNTAX', '\n' + block + '  - id: CHK-PY-SYNTAX', 1))
PY
}

# 12: a check a row resolves to that nothing runs
m_check_not_invoked() {
  python3 - <<'PY'
import pathlib
wf = pathlib.Path('.github/workflows/rule-enforcement.yml'); t = wf.read_text()
step = "      - name: CHK-SHELL-SYNTAX\n        if: always()\n        run: checks/check_shell_syntax.py\n\n"
assert step in t, 'CHK-SHELL-SYNTAX step not found'
wf.write_text(t.replace(step, '', 1))
PY
}

# 13: a rule edited without re-pinning the lock
m_drift() {
  python3 - <<'PY'
import pathlib
p = pathlib.Path('checks/proof-plan.md'); t = p.read_text()
old = '| P1 | Every tracked shell script parses |'
new = '| P1 | Every tracked shell script parses, always |'
assert old in t
p.write_text(t.replace(old, new, 1))
PY
}

# 17: a token the gate has not been told how to classify. The plan is untouched here on
# purpose: this is what an unclassified name looks like with nothing else wrong.
m_token_unclassified() {
  python3 - <<'PY'
import pathlib
p = pathlib.Path('checks/tokens.yml')
p.write_text('tokens: []\n')
PY
}

# 14: a claim made against an epoch that is not the lock's
m_claim_stale_epoch() {
  python3 - <<'PY'
import pathlib, re
p = pathlib.Path('checks/claims/proof-0001/01.claim.yml'); t = p.read_text()
p.write_text(re.sub(r'^rules_epoch: \S+$', 'rules_epoch: ' + 'f' * 64, t, flags=re.M))
PY
}

# 15: a claim with no answer behind it
m_probe_unanswered() { rm checks/claims/proof-0001/01.answer.yml; }

# 15: a challenge issued before the party said which epoch it was working against
m_probe_before_announce() {
  python3 - <<'PY'
import pathlib
p = pathlib.Path('checks/claims/proof-0001/01.probe.yml'); t = p.read_text()
p.write_text(t.replace('issued_at: 2026-12-21T22:05:00Z', 'issued_at: 2026-12-21T21:00:00Z'))
PY
}

# 15: a unit that was probed and never answered, past the window
m_probe_window_expired() {
  rm checks/claims/proof-0001/01.claim.yml checks/claims/proof-0001/01.answer.yml
}

# 16: an answer that is not about the rule it was asked about
m_probe_stale() {
  python3 - <<'PY'
import pathlib, re
p = pathlib.Path('checks/claims/proof-0001/01.answer.yml'); t = p.read_text()
p.write_text(re.sub(r'^rule_sha: \S+$', 'rule_sha: ' + 'e' * 64, t, flags=re.M))
PY
}

echo "proof: repo $repo at branch $branch"
echo

prepare_world

scenario green                    0  m_none
scenario rule-without-check      10 m_rule_without_check
scenario check-orphaned          11 m_check_orphaned
scenario check-unregistered      19 m_check_unregistered
scenario check-not-invoked       12 m_check_not_invoked
scenario drift                   13 m_drift
scenario token-unclassified      17 m_token_unclassified
scenario claim-stale-epoch       14 m_claim_stale_epoch
scenario probe-unanswered        15 m_probe_unanswered
scenario probe-before-announce   15 m_probe_before_announce
scenario probe-window-expired    15 m_probe_window_expired --now 2026-12-22T00:00:00Z
scenario probe-stale             16 m_probe_stale

echo "proof: $scenarios scenarios, $failures unexpected"
[ "$failures" -eq 0 ]
