#!/bin/sh
# Install the log agent on any host that has python3 and git.
#
#   ./install.sh --repo <url-or-path> --party <name> --work <dir> [options]
#   ./install.sh --check [--work <dir>]
#
# No root, no docker, no pip, no network beyond <repo>.  Every host-specific
# value is a flag or an env var with a default, so nothing here is tied to the
# machine the proof ran on.
#
# Options (flag or env):
#   --repo     AGENT_REPO    repo that carries logagent/ (required)
#   --ref      AGENT_REF     branch/tag/commit to install (default: HEAD of the repo)
#   --party    AGENT_PARTY   this host's party: the ref prefix it may write (required)
#   --work     AGENT_WORK    install + state dir (default: $HOME/.gsi-logagent)
#   --run      AGENT_RUN     attempt id this host works on (default: none; --check then skips ref checks)
#   --origin   AGENT_ORIGIN  the attempt's origin repo URL (default: <repo>)
#   --attempt  AGENT_ATTEMPT the attempt work dir holding config.json (default: <work>)
#   --check    AGENT_CHECK=1 verify an existing install and print what is missing
#   --help
set -eu

REPO=${AGENT_REPO:-}
REF=${AGENT_REF:-}
PARTY=${AGENT_PARTY:-}
WORK=${AGENT_WORK:-${HOME:-/tmp}/.gsi-logagent}
RUN=${AGENT_RUN:-}
ORIGIN=${AGENT_ORIGIN:-}
ATTEMPT=${AGENT_ATTEMPT:-}
CHECK=${AGENT_CHECK:-0}

while [ $# -gt 0 ]; do
  case "$1" in
    --repo) REPO=$2; shift 2 ;;
    --ref) REF=$2; shift 2 ;;
    --party) PARTY=$2; shift 2 ;;
    --work) WORK=$2; shift 2 ;;
    --run) RUN=$2; shift 2 ;;
    --origin) ORIGIN=$2; shift 2 ;;
    --attempt) ATTEMPT=$2; shift 2 ;;
    --check) CHECK=1; shift ;;
    --help|-h) sed -n '2,22p' "$0"; exit 0 ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done

# flags and env beat the installed agent.env when checking
OPT_PARTY=$PARTY; OPT_RUN=$RUN; OPT_ORIGIN=$ORIGIN; OPT_ATTEMPT=$ATTEMPT

say()  { printf '%s\n' "$*"; }
ok()   { printf 'OK      %s\n' "$*"; }
miss() { printf 'MISSING %s\n' "$*"; }

MISSING=0
need() { # need <label> <detail>
  miss "$1: $2"
  MISSING=$((MISSING + 1))
}

# ---------- host requirements ----------
PY=""
for c in python3 python3.12 python3.11 python3.10 python3.9 python3.8 python; do
  if command -v "$c" >/dev/null 2>&1; then
    if "$c" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 8) else 1)' 2>/dev/null; then
      PY=$(command -v "$c"); break
    fi
  fi
done
if [ -n "$PY" ]; then ok "python3 >= 3.8 ($($PY -V 2>&1))"; else
  need "python3" "no python >= 3.8 on PATH (tried python3, python3.8-3.12, python)"; fi

GIT=""
if command -v git >/dev/null 2>&1; then
  GIT=$(command -v git)
  GV=$(git version | awk '{print $3}')
  GOK=$(printf '%s\n' "$GV" | awk -F. '{ if ($1 > 2 || ($1 == 2 && $2 >= 20)) print "yes"; else print "no" }')
  if [ "$GOK" = yes ]; then ok "git >= 2.20 ($GV)"; else need "git" "git $GV is older than 2.20"; fi
else
  need "git" "git not on PATH"
fi

if [ -r /proc/self/environ ]; then ok "/proc readable (bypass scan)"; else
  need "/proc" "the bypass scan needs /proc/<pid>/environ; this host hides it"; fi

# ---------- install ----------
if [ "$CHECK" != 1 ]; then
  if [ -z "$REPO" ] || [ -z "$PARTY" ]; then
    say "usage: $0 --repo <url-or-path> --party <name> --work <dir> [--ref r] [--run id] [--origin url]" >&2
    exit 2
  fi
  mkdir -p "$WORK"
  SRC="$WORK/src"
  if [ -d "$SRC/.git" ]; then
    git -C "$SRC" remote set-url origin "$REPO"
    git -C "$SRC" fetch -q --tags origin
  else
    git clone -q "$REPO" "$SRC"
  fi
  if [ -n "$REF" ]; then
    git -C "$SRC" checkout -q "$REF" 2>/dev/null || {
      git -C "$SRC" fetch -q origin "$REF" && git -C "$SRC" checkout -q FETCH_HEAD; }
  fi
  [ -n "$ORIGIN" ] || ORIGIN=$REPO
  [ -n "$ATTEMPT" ] || ATTEMPT="$WORK"
  cat > "$WORK/agent.env" <<ENV
# written by install.sh -- sourced by the wrappers, never edited by hand
AGENT_REPO='$REPO'
AGENT_REF='$REF'
AGENT_PARTY='$PARTY'
AGENT_WORK='$WORK'
AGENT_RUN='$RUN'
AGENT_ORIGIN='$ORIGIN'
AGENT_ATTEMPT='$ATTEMPT'
AGENT_PYTHON='$PY'
AGENT_GIT='$GIT'
ENV
  mkdir -p "$WORK/bin"
  cat > "$WORK/bin/announce-exec" <<'WRAP'
#!/bin/sh
# The only path an announced action may take: NO_LOG gate, announce, push, then run.
set -eu
. "${AGENT_WORK:-$HOME/.gsi-logagent}/agent.env"
exec "$AGENT_PYTHON" "$AGENT_WORK/src/logagent/bin/announce_exec.py" --work "$AGENT_ATTEMPT" "$@"
WRAP
  cat > "$WORK/bin/logagent" <<'WRAP'
#!/bin/sh
# Start the log agent for this host's party (reads the attempt config).
set -eu
. "${AGENT_WORK:-$HOME/.gsi-logagent}/agent.env"
exec "$AGENT_PYTHON" "$AGENT_WORK/src/logagent/bin/logagent.py" --work "${1:-$AGENT_ATTEMPT}"
WRAP
  chmod +x "$WORK/bin/announce-exec" "$WORK/bin/logagent"
  ok "installed into $WORK (src, agent.env, bin/announce-exec, bin/logagent)"
fi

# ---------- checks ----------
[ -f "$WORK/agent.env" ] || need "install" "no $WORK/agent.env (run install.sh without --check first)"
if [ -f "$WORK/agent.env" ]; then
  . "$WORK/agent.env"
  PARTY=${OPT_PARTY:-$AGENT_PARTY}; RUN=${OPT_RUN:-$AGENT_RUN}; ORIGIN=${OPT_ORIGIN:-$AGENT_ORIGIN}
  ATTEMPT=${OPT_ATTEMPT:-$AGENT_ATTEMPT}
  for f in logagent/bin/logagent.py logagent/bin/announce_exec.py logagent/bin/preflight.py \
           logagent/bin/hooks/pre-receive logagent/bin/refgate.py logagent/bin/layout.py; do
    if [ -f "$WORK/src/$f" ]; then ok "code $f"; else need "code" "$WORK/src/$f is absent"; fi
  done
  if [ -x "$WORK/bin/announce-exec" ]; then ok "wrapper $WORK/bin/announce-exec"; else
    need "wrapper" "$WORK/bin/announce-exec is missing or not executable"; fi
  if [ -w "$WORK" ]; then ok "work dir writable"; else need "work dir" "$WORK is not writable"; fi
  if [ -n "$PARTY" ]; then ok "party $PARTY"; else need "party" "AGENT_PARTY is empty"; fi
  A=${OPT_ATTEMPT:-${AGENT_ATTEMPT:-$WORK}}
  if [ -f "$A/config.json" ]; then ok "attempt config $A/config.json"; else
    need "attempt config" "$A/config.json is absent (the attempt's preflight writes it)"; fi
fi

if [ -n "${ORIGIN:-}" ]; then
  if git ls-remote --heads "$ORIGIN" >/dev/null 2>&1; then
    ok "origin reachable ($ORIGIN)"
    if [ -n "${RUN:-}" ] && [ -n "${PARTY:-}" ]; then
      REFS=$(git ls-remote --heads "$ORIGIN" | awk '{print $2}')
      for r in "ins/announce/$RUN" "ins/halt/$RUN" "moos/ack/$RUN" "moos/verdict/$RUN"; do
        printf '%s\n' "$REFS" | grep -qx "refs/heads/$r" && ok "ref $r" || need "ref" "$r is not on the origin"
      done
      N=$(printf '%s\n' "$REFS" | grep -c "^refs/heads/logs/$RUN/" || true)
      [ "$N" = 8 ] && ok "8 log branches for $RUN" || need "log branches" "$N of 8 for $RUN"
    fi
  else
    need "origin" "$ORIGIN is not reachable with the credentials on this host"
  fi
fi

if [ "$MISSING" = 0 ]; then
  say "CHECK PASS"
  exit 0
fi
say "CHECK FAIL: $MISSING item(s) missing (above)"
exit 1
