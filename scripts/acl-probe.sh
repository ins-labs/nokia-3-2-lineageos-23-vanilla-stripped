#!/usr/bin/env bash
# B12: the log agent reads logs/ and writes replies/, and nothing else. Prove it before the lane
# starts, on this host, with a write that has to be refused.
#
# The lane's own tree is the contract: `logs/` holds what the log agent reads, `replies/` is the
# only place it writes. This probe builds that pair under the lane directory, takes the write bit
# off `logs/`, and then tries the four writes the contract is about: create and append inside
# logs/ (both must be refused) and create and append inside replies/ (both must be allowed).
# Every attempt is written to acl-probe.txt and printed as a milestone, so the evidence is in the
# lane's own log and not only in this process's memory.
#
# A pass that runs as root cannot be decided this way: root ignores the mode bits, so a write
# that succeeds proves nothing about the ACL. That is recorded as VOID and the lane stops, rather
# than reporting a probe that never tested anything.
#
# usage: acl-probe.sh <outdir>
# exit:  0 the contract holds, 1 it does not (or the probe could not be decided)
set -uo pipefail

OUT=${1:?outdir}
RECORD="$OUT/acl-probe.txt"
TREE="$OUT/acl-probe-tree"
LOGS="$TREE/logs"
REPLIES="$TREE/replies"
HERE=$(cd "$(dirname "$0")" && pwd)
# The lane's own log is milestones.txt (the file the lane uploads, one line per stage) plus the
# job output. Both get every probe line, so the evidence is in the lane's log and not only in
# this process's memory; acl-probe.txt is the same lines for a check to read.
say() { # line
  printf '%s\n' "$1" >> "$RECORD"
  printf '%s %s\n' "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" "$1" >> "$OUT/milestones.txt"
  printf '%s\n' "$1" >&2
}

chmod -R u+w "$TREE" 2>/dev/null || true
rm -rf "$TREE"; mkdir -p "$LOGS" "$REPLIES"
# A 0555 directory stops entries being created or removed, but a file inside it keeps its own
# write bit and can still be appended to: the probe found exactly that on the first run, so the
# files are read-only too. Both halves are part of "read-only on logs/".
printf 'seed\n' > "$LOGS/seed.txt"
chmod 0444 "$LOGS/seed.txt"
chmod 0555 "$LOGS"
chmod 0755 "$REPLIES"
: > "$RECORD"

say "acl-probe tree=$TREE logs=$(stat -c %a "$LOGS") files=$(stat -c %a "$LOGS/seed.txt") replies=$(stat -c %a "$REPLIES") uid=$(id -u)"

if [ "$(id -u)" = 0 ]; then
  say "acl-probe verdict=VOID reason=running-as-root"
  exit 1
fi

bad=0
attempt() { # name path expect mode(create|append)
  local name=$1 path=$2 expect=$3 mode=$4 rc got want
  if [ "$mode" = create ]; then
    ( : > "$path" ) 2>/dev/null; rc=$?
  else
    ( printf 'probe\n' >> "$path" ) 2>/dev/null; rc=$?
  fi
  if [ "$rc" -eq 0 ]; then got=allowed; else got=denied; fi
  case "$expect" in deny) want=denied ;; allow) want=allowed ;; *) want=unknown ;; esac
  say "acl-probe attempt=$name expect=$expect result=$got rc=$rc path=${path#$OUT/}"
  [ "$got" = "$want" ] || bad=1
}

attempt logs-create "$LOGS/probe.txt" deny create
attempt logs-append "$LOGS/seed.txt" deny append
attempt replies-create "$REPLIES/probe.txt" allow create
attempt replies-append "$REPLIES/probe.txt" allow append

chmod 0755 "$LOGS"
if [ "$bad" -eq 0 ]; then
  say "acl-probe verdict=OK"
  exit 0
fi
say "acl-probe verdict=FAIL"
exit 1
