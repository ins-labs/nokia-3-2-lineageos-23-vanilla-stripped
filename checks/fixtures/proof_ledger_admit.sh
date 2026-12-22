#!/usr/bin/env bash
# checks/fixtures/proof_ledger_admit.sh - make CHK-LEDGER-ADMIT refuse, one violation at a time.
#
# A check nobody has seen refuse is a check that may only ever pass. Each case under
# checks/fixtures/ledger-admit/ is a lane directory with exactly one thing wrong with the entry
# it proposes; this script runs the real check against each and asserts the exit code and the
# named FATAL, printing the check's own output so the refusal is visible, not asserted.
#
#   usage: checks/fixtures/proof_ledger_admit.sh
#   exit:  0 when every case behaved, 1 when one did not
set -uo pipefail

here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
check="$repo/checks/check_ledger_admit.py"
cases="$here/ledger-admit"

fails=0
total=0

run_case() { # dir want_rc want_code
  local dir=$1 want_rc=$2 want_code=$3 out rc
  total=$((total + 1))
  echo "--- $(basename "$dir")"
  out=$(python3 "$check" "$dir" 2>&1)
  rc=$?
  printf '%s\n' "$out" | sed 's/^/    /'
  if [ "$rc" != "$want_rc" ]; then
    echo "    PROOF FAIL: exit $rc, wanted $want_rc"
    fails=$((fails + 1))
    return
  fi
  if [ "$want_code" != "-" ] && ! printf '%s' "$out" | grep -q "FATAL CHK-LEDGER-ADMIT $want_code"; then
    echo "    PROOF FAIL: no FATAL CHK-LEDGER-ADMIT $want_code in the output"
    fails=$((fails + 1))
    return
  fi
  if [ "$want_code" = "-" ]; then
    echo "    PROOF OK: exit $rc"
  else
    echo "    PROOF OK: exit $rc $want_code"
  fi
}

run_case "$cases/pass-variant"      0 -
run_case "$cases/pass-control"      0 -
run_case "$cases/dup-inflight"      1 LEDGER-DUP-INFLIGHT
run_case "$cases/dup-existing"      1 LEDGER-DUP-EXISTING
run_case "$cases/diff-multi"        1 LEDGER-DIFF-MULTI
run_case "$cases/diff-none"         1 LEDGER-DIFF-NONE
run_case "$cases/diff-other"        1 LEDGER-DIFF-OTHER
run_case "$cases/variable-unknown"  1 LEDGER-VARIABLE-UNKNOWN
run_case "$cases/parent-unknown"    1 LEDGER-PARENT-UNKNOWN
run_case "$cases/schema-missing"    1 LEDGER-SCHEMA
run_case "$cases/bad-artifact-hash" 1 LEDGER-SCHEMA
run_case "$cases/config-conflict"   1 LEDGER-CONFIG-CONFLICT
run_case "$cases/no-config"         1 LEDGER-NO-CONFIG

# DEF-3's clauses, one planted fault each. The config map is now the thing the recorded hash
# commits to, so each way of making the map not the map DEF-3 describes is its own case.
run_case "$cases/config-sha-wrong"      1 LEDGER-CONFIG-SHA
run_case "$cases/parent-sha-wrong"      1 LEDGER-PARENT-SHA
run_case "$cases/config-excluded-key"   1 LEDGER-CONFIG-EXCLUDED-KEY
run_case "$cases/config-run-identity"   1 LEDGER-CONFIG-RUN-IDENTITY
run_case "$cases/config-float"          1 LEDGER-CONFIG-TYPE
run_case "$cases/keyset-variant"        1 LEDGER-KEYSET
run_case "$cases/empty-config"          1 LEDGER-NO-CONFIG

# DEF-3's included side as a closed vocabulary, and the map bound to the dispatch record rather
# than to its own row. One planted fault each: a key the definition does not include, a key it
# includes but no artefact records the dispatched value of, a lane with no dispatch record at
# all, a map that disagrees with the argv the lane ran, and a map that drops a setting the argv
# fixes.
run_case "$cases/config-key-unknown"    1 LEDGER-CONFIG-KEY-UNKNOWN
run_case "$cases/dispatch-unbound"      1 LEDGER-DISPATCH-UNBOUND
run_case "$cases/dispatch-mismatch"     1 LEDGER-DISPATCH-MISMATCH
run_case "$cases/dispatch-key-missing"  1 LEDGER-DISPATCH-KEY-MISSING
run_case "$cases/dispatch-key-unbound"  1 LEDGER-DISPATCH-KEY-UNBOUND

# DEF-3's canonical form is the plan's own json.dumps call, `ensure_ascii=True`. A non-ASCII
# value hashes to two different strings under the two settings, so this compares the check's
# hash with the definition's, written out here from DEF-3 rather than taken from the check.
echo "--- the canonical form is DEF-3's, byte for byte"
total=$((total + 1))
if python3 - "$repo" <<'PY'
import hashlib, importlib.util, json, sys
from pathlib import Path

spec = importlib.util.spec_from_file_location("cla", Path(sys.argv[1]) / "checks/check_ledger_admit.py")
cla = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cla)

cfg = {"qemu.cpu": "max,pauth-impdef=on", "guest.prop.ro.product.model": "Nokia 3.2 \u2713"}
want = hashlib.sha256(json.dumps(cfg, sort_keys=True, separators=(",", ":"),
                                 ensure_ascii=True).encode("utf-8")).hexdigest()
loose = hashlib.sha256(json.dumps(cfg, sort_keys=True, separators=(",", ":"),
                                  ensure_ascii=False).encode("utf-8")).hexdigest()
assert want != loose, "the value does not exercise the ascii escaping"
sys.exit(0 if cla.config_sha_of(cfg) == want else 1)
PY
then
  echo "    PROOF OK: the check hashes what DEF-3 hashes, not what ensure_ascii=False would"
else
  echo "    PROOF FAIL: the check's canonical form is not DEF-3's"
  fails=$((fails + 1))
fi

# The check itself, when its input is not there at all: exit 2, never a silent pass.
empty=$(mktemp -d)
run_case "$empty" 2 LEDGER-MISSING
rm -rf "$empty"

echo
echo "$((total - fails))/$total cases behaved"
[ "$fails" -eq 0 ]
