#!/usr/bin/env bash
# checks/fixtures/proof_probe_record.sh - make CHK-PROBE-RECORD refuse a probe record that breaks D14.
#
# D14 allows one probe per epoch, off the halt path. The records are the ones CHK-CONTEXT-EPOCH
# already reads, so every case here is a small claims tree this script writes - no lane, no
# repository state, and the same tree decides the same way anywhere.
#
#   usage: checks/fixtures/proof_probe_record.sh
#   exit:  0 when every case behaved, 1 when one did not
set -uo pipefail

here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
check="$repo/checks/check_probe_record.py"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

fails=0
total=0
report() {  # report <name> <expected exit> <actual exit>
  total=$((total + 1))
  if [ "$2" -eq "$3" ]; then echo "    exit: $3 (expected $2)  PASS"
  else echo "    exit: $3 (expected $2)  FAIL"; fails=$((fails + 1)); fi
}
named() {  # named <file> <pattern> <what>
  total=$((total + 1))
  if grep -q "$2" "$1"; then echo "    $3  PASS"; else echo "    $3  FAIL"; fails=$((fails + 1)); fi
}

world() {  # world <dir> - a minimal tree the check can read
  mkdir -p "$1/checks"
  : > "$1/checks/registry.yml"
  cp -a "$repo/checks/claims" "$1/checks/claims" 2>/dev/null || mkdir -p "$1/checks/claims"
}

unit() {  # unit <root> <name> <seq> <epoch> <nonce>
  local d="$1/checks/claims/$2"
  mkdir -p "$d"
  printf 'unit: %s\nparty: harness\nrules_sha: %s\nannounced_at: 2026-12-22T10:00:00Z\n' \
    "$2" "$4" > "$d/$3.announce.yml"
  printf 'unit: %s\nissued_by: verifier\nissued_at: 2026-12-22T10:05:00Z\nrule: C3\nnonce: %s\n' \
    "$2" "$5" > "$d/$3.probe.yml"
}

echo "== one probe in one epoch: the record holds"
world "$work/one"; unit "$work/one" u1 01 epoch-a nonce-1
python3 "$check" "$work/one" > "$work/one.out" 2>&1; rc=$?
sed 's/^/    /' "$work/one.out"; report one-probe 0 "$rc"
echo

echo "== two probes against the same epoch: refused, one per epoch is the allowance"
world "$work/two"; unit "$work/two" u1 01 epoch-a nonce-1; unit "$work/two" u2 01 epoch-a nonce-2
python3 "$check" "$work/two" > "$work/two.out" 2>&1; rc=$?
sed 's/^/    /' "$work/two.out"; report two-probes-one-epoch 1 "$rc"
named "$work/two.out" 'PROBE-PER-EPOCH' "the finding names the row"
echo

echo "== the same nonce in two epochs: a replayable challenge, refused"
world "$work/reuse"; unit "$work/reuse" u1 01 epoch-a nonce-x; unit "$work/reuse" u2 01 epoch-b nonce-x
python3 "$check" "$work/reuse" > "$work/reuse.out" 2>&1; rc=$?
sed 's/^/    /' "$work/reuse.out"; report nonce-reused 1 "$rc"
named "$work/reuse.out" 'PROBE-NONCE-REUSED' "the finding names the nonce"
echo

echo "== a probe issued while the unit is halting: refused"
world "$work/halt"; unit "$work/halt" u1 01 epoch-a nonce-1
: > "$work/halt/checks/claims/u1/halt"
python3 "$check" "$work/halt" > "$work/halt.out" 2>&1; rc=$?
sed 's/^/    /' "$work/halt.out"; report probe-on-halt-path 1 "$rc"
named "$work/halt.out" 'PROBE-ON-HALT-PATH' "the finding names the halt"
echo

echo "== an empty record: nothing to judge, and it says so rather than passing silently"
world "$work/empty"; rm -rf "$work/empty/checks/claims"; mkdir -p "$work/empty/checks/claims"
python3 "$check" "$work/empty" > "$work/empty.out" 2>&1; rc=$?
sed 's/^/    /' "$work/empty.out"; report empty 0 "$rc"
named "$work/empty.out" 'nothing to judge' "the pass says there was nothing to judge"
echo

echo "proof: $((total - fails))/$total cases behaved"
[ "$fails" -eq 0 ]
