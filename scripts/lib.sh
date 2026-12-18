#!/usr/bin/env bash
# Shared helpers. Source after pins.env.
set -euo pipefail

log() { printf '%s %s\n' "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" "$*" >&2; }
die() { log "FAIL: $*"; exit 1; }

WORK="${ROM_WORK:-${RUNNER_TEMP:-/tmp}/romtest}"
mkdir -p "$WORK"

verify_file() { # path size sha256
  local p=$1 want_size=$2 want_sha=$3 as ah
  [ -f "$p" ] || die "missing $p"
  as=$(stat -c %s "$p")
  [ "$as" = "$want_size" ] || die "size mismatch for $p: got $as want $want_size"
  ah=$(sha256sum "$p" | cut -d' ' -f1)
  [ "$ah" = "$want_sha" ] || die "sha256 mismatch for $p: got $ah want $want_sha"
  log "verified $(basename "$p"): $as bytes, sha256 $ah"
}

fetch_verified() { # url path size sha256
  local url=$1 path=$2 size=$3 sha=$4
  if [ -f "$path" ] && [ "$(stat -c %s "$path")" = "$size" ] \
     && [ "$(sha256sum "$path" | cut -d' ' -f1)" = "$sha" ]; then
    log "already have $(basename "$path"), verified"
    return 0
  fi
  log "downloading $url"
  curl -fL --retry 6 --retry-delay 5 --retry-all-errors --connect-timeout 20 -o "$path.part" "$url" \
    || die "download failed: $url"
  mv "$path.part" "$path"
  verify_file "$path" "$size" "$sha"
}

ext4_stat() { # image key
  debugfs -R stats "$1" 2>/dev/null | awk -F: -v k="$2" '$1 ~ k {gsub(/[ \t]/,"",$2); print $2; exit}'
}

dump_tree() { # image outdir
  rm -rf "$2"
  mkdir -p "$2"
  debugfs -R "rdump / $2" "$1" > "$2.rdump.log" 2>&1
}

tree_paths() { ( cd "$1" && find . -mindepth 1 | LC_ALL=C sort ); }

tree_file_hashes() { ( cd "$1" && find . -type f -print0 | xargs -0 -r sha256sum | LC_ALL=C sort -k2 ); }
