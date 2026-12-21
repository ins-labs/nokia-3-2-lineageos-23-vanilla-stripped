#!/usr/bin/env bash
# live_publish: publish the raw guest console, logcat, gate log and frame to this run's
# branch from inside the process that lives for the whole pass. Kept in its own file with no
# shell options and no top-level work, because it is sourced by both lib.sh (a -e shell) and
# live-session.sh (deliberately not a -e shell, where sourcing lib.sh would change behaviour).

live_publish() { # outdir
  local out=$1 tok=${GH_TOKEN:-${GITHUB_TOKEN:-}}
  [ -n "${GITHUB_RUN_ID:-}" ] && [ -n "${GITHUB_REPOSITORY:-}" ] && [ -n "$tok" ] || return 0
  local state="$out/live-state" dir="$out/live-state/repo" variant br repo off size rel
  local lcoff lcsize lcrel lc="$out/guest-logcat.txt"
  local ho hsize hrel hf="$out/qemu-host.log"
  variant=$(basename "$out"); variant=${variant#out-}
  br="run-logs/$GITHUB_RUN_ID"
  rel="logs/$GITHUB_RUN_ID-$variant.log"
  repo="https://x-access-token:$tok@github.com/$GITHUB_REPOSITORY.git"
  mkdir -p "$state" "$out" 2>/dev/null || return 0
  if [ ! -d "$dir/.git" ]; then
    if ! git clone -q --depth 1 --branch "$br" "$repo" "$dir" 2>/dev/null; then
      rm -rf "$dir"; mkdir -p "$dir/logs"
      git -C "$dir" init -q 2>/dev/null || return 0
      git -C "$dir" remote add origin "$repo" 2>/dev/null || true
      git -C "$dir" checkout -q -b "$br" 2>/dev/null || true
    fi
    mkdir -p "$dir/logs" 2>/dev/null || true
    if [ ! -f "$dir/$rel" ]; then
      { echo "# raw guest console, run $GITHUB_RUN_ID, variant $variant"
        echo "# appended as the guest writes it; timestamps are the guest's own"; } > "$dir/$rel"
    fi
  fi
  off=$(cat "$state/offset" 2>/dev/null || echo 0)
  size=$(stat -c %s "$out/serial.log" 2>/dev/null || echo 0)
  # A feed write must never be able to fail the pass. Run 50720098259 died at 03:35:11Z with
  # `lib.sh: line 768: .../live-state/repo/logs/50720098259-control-logcat.log: No such file or
  # directory`, which the hard stream gate then read as "a log stream ended mid-attempt" and
  # failed the lane for. Re-create the directories on every call and never let a redirect abort.
  mkdir -p "$dir/logs" "$dir/win" 2>/dev/null || true
  lcrel="logs/$GITHUB_RUN_ID-$variant-logcat.log"
  lcoff=$(cat "$state/offset-logcat" 2>/dev/null || echo 0)
  lcsize=$(stat -c %s "$lc" 2>/dev/null || echo 0)
  local grew=0
  if [ "${size:-0}" -gt "${off:-0}" ] 2>/dev/null; then
    tail -c +$((off + 1)) "$out/serial.log" >> "$dir/$rel" 2>/dev/null || return 0
    echo "$size" > "$state/offset" 2>/dev/null || true
    grew=1
  fi
  # The guest's logcat goes into the same feed as a sibling file: interleaving it into the
  # console file would mix the kernel record with thousands of log lines and make both harder
  # to read. Lines are verbatim, with the guest's own threadtime stamps.
  if [ "${lcsize:-0}" -gt "${lcoff:-0}" ] 2>/dev/null; then
    [ -f "$dir/$lcrel" ] || { echo "# full guest logcat, all buffers, threadtime, run $GITHUB_RUN_ID, variant $variant"
                               echo "# appended as the guest writes it; timestamps are the guest's own"; } > "$dir/$lcrel" 2>/dev/null || true
    # A feed is not an archive: the artifact keeps every line, the branch stops at a size that
    # still pushes in seconds, and says where it stopped.
    local cap=$((16 * 1024 * 1024)) published
    published=$(stat -c %s "$dir/$lcrel" 2>/dev/null || echo 0)
    if [ "${published:-0}" -lt "$cap" ]; then
      tail -c +$((lcoff + 1)) "$lc" >> "$dir/$lcrel" 2>/dev/null || return 0
    elif ! grep -q 'HARNESS-LOGCAT-FEED-TRUNCATED' "$dir/$lcrel" 2>/dev/null; then
      echo "# HARNESS-LOGCAT-FEED-TRUNCATED at ${published} bytes; the full logcat is in the run artifact as guest-logcat.txt" >> "$dir/$lcrel"
    fi
    echo "$lcsize" > "$state/offset-logcat" 2>/dev/null || true
    grew=1
  fi
  hrel="logs/$GITHUB_RUN_ID-$variant-host.log"
  ho=$(cat "$state/offset-host" 2>/dev/null || echo 0)
  hsize=$(stat -c %s "$hf" 2>/dev/null || echo 0)
  if [ "${hsize:-0}" -gt "${ho:-0}" ] 2>/dev/null; then
    [ -f "$dir/$hrel" ] || echo "# host stream: QEMU argv, version and host, then QEMU stderr, run $GITHUB_RUN_ID, variant $variant" > "$dir/$hrel" 2>/dev/null || true
    tail -c +$((ho + 1)) "$hf" >> "$dir/$hrel" 2>/dev/null || return 0
    echo "$hsize" > "$state/offset-host" 2>/dev/null || true
    grew=1
  fi
  # The gate's own lines, published so the two stream proofs are readable live instead of only in
  # the artifact at the end. Appended by offset like the other feeds, plus the current state line
  # whenever it changes.
  local grel="logs/$GITHUB_RUN_ID-$variant-gate.log" go gsize
  go=$(cat "$state/offset-gate" 2>/dev/null || echo 0)
  gsize=$(stat -c %s "$out/stream-gate.log" 2>/dev/null || echo 0)
  if [ "${gsize:-0}" -gt "${go:-0}" ] 2>/dev/null; then
    [ -f "$dir/$grel" ] || echo "# stream gate: host and guest log-stream proofs, run $GITHUB_RUN_ID, variant $variant" > "$dir/$grel" 2>/dev/null || true
    tail -c +$((go + 1)) "$out/stream-gate.log" >> "$dir/$grel" 2>/dev/null || return 0
    echo "$gsize" > "$state/offset-gate" 2>/dev/null || true
    grew=1
  fi
  if [ -f "$out/stream-gate.state" ]; then
    local gstate="$dir/logs/$GITHUB_RUN_ID-$variant-gate-state.txt"
    cmp -s "$out/stream-gate.state" "$gstate" 2>/dev/null || { cp -f "$out/stream-gate.state" "$gstate" 2>/dev/null && grew=1; }
  fi
  # The frame itself, the moment it lands. The artifact only exists once the job ends, so a lane
  # held open for hours cannot hand over its own evidence: run 50714475017 satisfied all four
  # capture conditions at 02:58 and its PNG was unreachable until the job was cancelled. Publishing
  # it beside the console costs one small binary per lane and removes that whole class of wait.
  local wrel="win/$GITHUB_RUN_ID-$variant.png" wsrc="$out/hostshare/guest-settings.png"
  if [ -s "$wsrc" ]; then
    mkdir -p "$dir/win" 2>/dev/null || true
    if ! cmp -s "$wsrc" "$dir/$wrel" 2>/dev/null; then
      cp -f "$wsrc" "$dir/$wrel" 2>/dev/null && grew=1
    fi
  fi
  [ "$grew" = 1 ] || return 0
  git -C "$dir" add -A >/dev/null 2>&1 || true
  git -C "$dir" -c user.name=live-log -c user.email=live-log@users.noreply.github.com \
    commit -qm "console $(date -u '+%H:%M:%SZ')" >/dev/null 2>&1 || true
  if timeout 45 git -C "$dir" push -q origin "HEAD:refs/heads/$br" >/dev/null 2>>"$out/live-push.log"; then
    echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') pushed console=$(wc -c < "$dir/$rel" 2>/dev/null) logcat=$(wc -c < "$dir/$lcrel" 2>/dev/null || echo 0) host=$(wc -c < "$dir/$hrel" 2>/dev/null || echo 0) bytes" >> "$out/live-push.log"
  else
    echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') HARNESS-LIVELOG-FAILED $GITHUB_RUN_ID push rejected or timed out" >> "$out/live-push.log"
  fi
  return 0
}
