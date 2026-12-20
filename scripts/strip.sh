#!/usr/bin/env bash
# Reproduce the stripped image from the published source asset, and prove what changed.
#
# The gate is the filesystem, not the byte hash of the raw image: e2fsck stamps the
# superblock with the wall clock and rm rewrites directory and inode timestamps, so two
# runs of the same commands hash differently. What is reproducible, and what this script
# asserts, is: identical source, identical geometry, clean fsck, an exact path diff, and
# every surviving file byte-identical.
set -euo pipefail
cd "$(dirname "$0")"
source ./pins.env
source ./lib.sh

REPO_DIR="$(cd .. && pwd)"
CMDS="${CMDS_FILE:-strip/cmds5.txt}"
case "$CMDS" in /*) ;; *) CMDS="$REPO_DIR/$CMDS" ;; esac
OUT_XZ="$WORK/LineageOS-23.2-20260524-VANILLA-EXT4-GSI-libhwui-fix-stripped.img.xz"
RESULT="$WORK/strip-result.json"

[ -f "$CMDS" ] || die "missing $CMDS"
# The debloat set is pinned. cmds3 and cmds4 strip ManagedProvisioning, the SIM stack, both
# browsers and the backup agents by mistake; a run that quietly fell back to one of those would
# still look green, so the hash decides, not the filename.
CMDS_GOT=$(sha256sum "$CMDS" | cut -d' ' -f1)
if [ "$CMDS_GOT" != "$CMDS_SHA256" ]; then
  die "the strip would apply $CMDS (sha256 $CMDS_GOT), which is not the pinned debloat set ${CMDS_FILE_PIN} (sha256 $CMDS_SHA256). Refusing to strip an image with the wrong set."
fi
log "strip manifest: $CMDS sha256=$CMDS_GOT pinned=${CMDS_FILE_PIN} commands=$(grep -c . "$CMDS")"
log "work dir: $WORK"

fetch_verified "$GSI_ASSET_URL" "$WORK/source.img.xz" "$GSI_ASSET_SIZE" "$GSI_ASSET_SHA256"

log "decompressing source"
xz -dc "$WORK/source.img.xz" > "$WORK/base.img"
verify_file "$WORK/base.img" "$GSI_RAW_SIZE" "$GSI_RAW_SHA256"

BASE_BLOCKS=$(ext4_stat "$WORK/base.img" 'Block count')
BASE_FREE_BLOCKS=$(ext4_stat "$WORK/base.img" 'Free blocks')
BASE_FREE_INODES=$(ext4_stat "$WORK/base.img" 'Free inodes')
log "source: $BASE_BLOCKS blocks, $BASE_FREE_BLOCKS free blocks, $BASE_FREE_INODES free inodes"

log "copying and applying $(wc -l < "$CMDS") debugfs commands"
cp --sparse=always "$WORK/base.img" "$WORK/stripped.img"
debugfs -w -f "$CMDS" "$WORK/stripped.img" > "$WORK/debugfs.log" 2>&1 || die "debugfs exited non-zero"
DEBUGFS_NOTFOUND=$(grep -c 'File not found' "$WORK/debugfs.log" || true)
log "debugfs: $DEBUGFS_NOTFOUND 'file not found' lines (directories listed twice by the generator; harmless)"

# --- the fix that makes the image bootable -------------------------------------------------
# /system/bin/odsign DT_NEEDEDs libstatspull.so and libstatssocket.so. The source image ships
# both only inside com.android.os.statsd.apex, and the linker's [system] namespace searches
# /system/lib64 and /system/system_ext/lib64 and nothing else, so odsign cannot link, init blocks
# in post-fs-data, and zygote never starts. Put both libraries where the namespace already looks,
# in the image itself.
STATSD_APEX="/system/apex/com.android.os.statsd.apex"
INJECT_MODE="${INJECT_MODE:-copy}"   # copy = libraries in the image; symlink = point at the APEX; off = neither
INJECT_LIBS="libstatspull.so libstatssocket.so"
INJECTED_PATHS=""
INJECTED_RELS=""
rm -f "$WORK/statsd.apex"
rm -rf "$WORK/apexpayload"; mkdir -p "$WORK/apexpayload"
if debugfs -R "dump $STATSD_APEX $WORK/statsd.apex" "$WORK/stripped.img" >/dev/null 2>&1 && [ -s "$WORK/statsd.apex" ]; then
  unzip -o -q "$WORK/statsd.apex" apex_payload.img -d "$WORK/apexpayload" || die "statsd APEX has no apex_payload.img"
  for lib in $INJECT_LIBS; do
    if [ "$INJECT_MODE" = off ]; then continue; fi
    if [ "$INJECT_MODE" = symlink ]; then
      # Same goal, different mechanism: leave the libraries in the APEX and point the system
      # namespace at them. The linker follows a link only if the real path is permitted, so this
      # lane answers whether the namespace problem can be closed by a link alone.
      debugfs -w -R "symlink /system/lib64/$lib /apex/com.android.os.statsd/lib64/$lib" "$WORK/stripped.img" >> "$WORK/debugfs.log" 2>&1 || die "could not symlink /system/lib64/$lib"
      log "symlinked /system/lib64/$lib -> /apex/com.android.os.statsd/lib64/$lib"
      INJECTED_PATHS="$INJECTED_PATHS /system/lib64/$lib"
      INJECTED_RELS="$INJECTED_RELS ./system/lib64/$lib"
      continue
    fi
    rm -f "$WORK/$lib"
    debugfs -R "dump /lib64/$lib $WORK/$lib" "$WORK/apexpayload/apex_payload.img" >/dev/null 2>&1 || die "could not extract $lib from the statsd APEX"
    debugfs -w -R "write $WORK/$lib /system/lib64/$lib" "$WORK/stripped.img" >> "$WORK/debugfs.log" 2>&1 || die "could not write /system/lib64/$lib into the image"
    debugfs -w -R "sif /system/lib64/$lib mode 0100644" "$WORK/stripped.img" >> "$WORK/debugfs.log" 2>&1 || true
    debugfs -w -R "sif /system/lib64/$lib uid 1000" "$WORK/stripped.img" >> "$WORK/debugfs.log" 2>&1 || true
    debugfs -w -R "sif /system/lib64/$lib gid 1000" "$WORK/stripped.img" >> "$WORK/debugfs.log" 2>&1 || true
    log "injected $lib ($(stat -c %s "$WORK/$lib") bytes) at /system/lib64/$lib"
    INJECTED_PATHS="$INJECTED_PATHS /system/lib64/$lib"
    INJECTED_RELS="$INJECTED_RELS ./system/lib64/$lib"
  done
else
  die "the statsd APEX is not where this fix expects it ($STATSD_APEX)"
fi

# --- mode "all": every APEX library the image lacks goes into /system/lib64 ---------------
# odsign is only the first binary that cannot link: the image's [system] namespace has no path
# into any APEX, so every /system/bin binary whose DT_NEEDED lives in an APEX fails the same way
# (56 of them in the untouched image: libandroidicu and the rest of i18n for zygote, the statsd
# libraries, the graphics HALs). Copying odsign's two libraries proves the mechanism and leaves
# the rest broken. This mode closes the mechanism: for every APEX in /system/apex and
# /system/system_ext/apex, unpack the payload and write every lib64/*.so that /system/lib64 does
# not already have. Existing libraries are never overwritten, and a failed write is logged and
# skipped rather than aborting the lane, so one full partition does not lose the whole run.
if [ "$INJECT_MODE" = all ]; then
  AX="$WORK/apex-all"; rm -rf "$AX"; mkdir -p "$AX"
  : > "$AX/list"
  for d in /system/apex /system/system_ext/apex; do
    debugfs -R "ls -p $d" "$WORK/stripped.img" 2>/dev/null \
      | awk -F/ -v d="$d" 'NF>6 && $6 ~ /\.apex$/ {print d"/"$6}' >> "$AX/list"
  done
  sort -u -o "$AX/list" "$AX/list"
  log "injectall: $(wc -l < "$AX/list") APEX files to unpack"
  APEXES=0; ADDED=0; PRESENT=0; FAILED=0
  while read -r apx; do
    [ -n "$apx" ] || continue
    base=$(basename "$apx" .apex)
    rm -rf "$AX/$base"; mkdir -p "$AX/$base"
    debugfs -R "dump $apx $AX/$base.apex" "$WORK/stripped.img" >/dev/null 2>&1 || { log "injectall: could not dump $apx"; continue; }
    unzip -o -q "$AX/$base.apex" apex_payload.img -d "$AX/$base" 2>/dev/null || { log "injectall: $apx has no apex_payload.img"; continue; }
    APEXES=$((APEXES+1))
    debugfs -R "ls -p /lib64" "$AX/$base/apex_payload.img" 2>/dev/null \
      | awk -F/ 'NF>6 && $6 ~ /\.so$/ {print $6}' | sort -u > "$AX/$base.solist"
    while read -r so; do
      [ -n "$so" ] || continue
      if debugfs -R "stat /system/lib64/$so" "$WORK/stripped.img" 2>&1 | grep -q 'Inode:'; then
        PRESENT=$((PRESENT+1)); continue
      fi
      rm -f "$AX/$so"
      debugfs -R "dump /lib64/$so $AX/$so" "$AX/$base/apex_payload.img" >/dev/null 2>&1 || { log "injectall: could not extract $so from $apx"; FAILED=$((FAILED+1)); continue; }
      if debugfs -w -R "write $AX/$so /system/lib64/$so" "$WORK/stripped.img" >> "$WORK/debugfs.log" 2>&1; then
        debugfs -w -R "sif /system/lib64/$so mode 0100644" "$WORK/stripped.img" >/dev/null 2>&1 || true
        debugfs -w -R "sif /system/lib64/$so uid 1000" "$WORK/stripped.img" >/dev/null 2>&1 || true
        debugfs -w -R "sif /system/lib64/$so gid 1000" "$WORK/stripped.img" >/dev/null 2>&1 || true
        ADDED=$((ADDED+1))
        INJECTED_PATHS="$INJECTED_PATHS /system/lib64/$so"
        INJECTED_RELS="$INJECTED_RELS ./system/lib64/$so"
        log "injectall: +/system/lib64/$so ($(stat -c %s "$AX/$so") B) from $apx"
      else
        FAILED=$((FAILED+1)); log "injectall: WRITE FAILED /system/lib64/$so from $apx"
      fi
    done < "$AX/$base.solist"
    rm -f "$AX/$base.apex"
  done < "$AX/list"
  log "injectall: payloads=$APEXES added=$ADDED already-present=$PRESENT failed=$FAILED"
  [ "$ADDED" -gt 0 ] || die "injectall added no libraries"
fi

# --- the harness, inside the image ---------------------------------------------------------
# Every lane has depended on pushing this instrumentation into /vendor over adb while the base VM
# was up, and that push is the least reliable part of the whole thing: adb root kills adbd, a TCP
# serial does not reconnect, and under load the base VM answers "device offline" for minutes. The
# instrumentation is just files. Put them in /system/etc, which init already parses and which this
# build already writes to, and the guest runs them on every boot with no adb in the path at all.
if [ "${INSTRUMENT:-off}" = image ]; then
  INST="$WORK/instrument"; rm -rf "$INST"; mkdir -p "$INST"
  sed 's|/vendor/etc/|/system/etc/harness/|g' "$REPO_DIR/scripts/harness-vendor/zz-harness-serial.rc" > "$INST/zz-harness-serial.rc"
  debugfs -w -R "mkdir /system/etc/harness" "$WORK/stripped.img" >> "$WORK/debugfs.log" 2>&1 || true
  for f in harness-evidence.sh harness-dump.sh harness-console.sh apexd-watch.sh harness-phonehome.sh harness-regen.sh harness-shim.sh harness-win.sh; do
    [ -f "$REPO_DIR/scripts/harness-vendor/$f" ] || continue
    cp "$REPO_DIR/scripts/harness-vendor/$f" "$INST/$f"
    debugfs -w -R "write $INST/$f /system/etc/harness/$f" "$WORK/stripped.img" >> "$WORK/debugfs.log" 2>&1 || log "instrument: could not write $f"
    debugfs -w -R "sif /system/etc/harness/$f mode 0100755" "$WORK/stripped.img" >> "$WORK/debugfs.log" 2>&1 || true
    INJECTED_PATHS="$INJECTED_PATHS /system/etc/harness/$f"
    INJECTED_RELS="$INJECTED_RELS ./system/etc/harness/$f"
  done
  # A brand-new rc in /system/etc/init is not picked up: init logs vold.rc, wifi.rc,
  # wificond.rc and never reaches a file added next to them, under either name we tried.
  # Append the same content to an rc init demonstrably parses instead.
  debugfs -R "dump /system/etc/init/atrace.rc $INST/atrace.rc" "$WORK/stripped.img" >/dev/null 2>&1 || true
  if [ -s "$INST/atrace.rc" ]; then
    { cat "$INST/atrace.rc"; echo; echo "# --- harness instrumentation, appended by the build ---"; cat "$INST/zz-harness-serial.rc"; } > "$INST/atrace.rc.new"
    debugfs -w -R "rm /system/etc/init/atrace.rc" "$WORK/stripped.img" >> "$WORK/debugfs.log" 2>&1 || true
    debugfs -w -R "write $INST/atrace.rc.new /system/etc/init/atrace.rc" "$WORK/stripped.img" >> "$WORK/debugfs.log" 2>&1 || log "instrument: could not rewrite atrace.rc"
    debugfs -w -R "sif /system/etc/init/atrace.rc mode 0100644" "$WORK/stripped.img" >> "$WORK/debugfs.log" 2>&1 || true
    debugfs -R "dump /system/etc/init/atrace.rc $INST/atrace.rc.check" "$WORK/stripped.img" >/dev/null 2>&1 || true
    debugfs -R "stat /system/etc/init/atrace.rc" "$WORK/stripped.img" 2>/dev/null | grep -iE 'Inode:|Size:' | tr '\n' ' ' | sed 's/^/instrument: stat /' || true
    log "instrument: readback=$(wc -c < "$INST/atrace.rc.check" 2>/dev/null || echo 0) B, readback harness lines=$(grep -c harness "$INST/atrace.rc.check" 2>/dev/null || echo 0), readback tail: $(tail -2 "$INST/atrace.rc.check" 2>/dev/null | tr '\n' '|')"
    log "instrument: atrace.rc orig=$(wc -c < "$INST/atrace.rc") B, harness rc=$(wc -c < "$INST/zz-harness-serial.rc") B, new=$(wc -c < "$INST/atrace.rc.new") B, services=$(grep -c '^service ' "$INST/atrace.rc.new")"
    debugfs -w -R "write $INST/zz-harness-serial.rc /system/etc/init/zz-harness-serial.rc" "$WORK/stripped.img" >> "$WORK/debugfs.log" 2>&1 || true
    INJECTED_PATHS="$INJECTED_PATHS /system/etc/init/zz-harness-serial.rc"
    INJECTED_RELS="$INJECTED_RELS ./system/etc/init/zz-harness-serial.rc"
  else
    log "instrument: could not read atrace.rc; nothing appended"
  fi
  printf 'on\n' > "$INST/harness-win.on"
  debugfs -w -R "write $INST/harness-win.on /system/etc/harness/harness-win.on" "$WORK/stripped.img" >> "$WORK/debugfs.log" 2>&1 || true
  INJECTED_PATHS="$INJECTED_PATHS /system/etc/harness/harness-win.on"
  INJECTED_RELS="$INJECTED_RELS ./system/etc/harness/harness-win.on"
  # The directory itself is an added path too, and the diff counts it.
  INJECTED_PATHS="$INJECTED_PATHS /system/etc/harness"
  INJECTED_RELS="$INJECTED_RELS ./system/etc/harness"
  log "instrument: harness files written into /system/etc/harness"
fi

log "e2fsck -fy"
e2fsck -fy "$WORK/stripped.img" > "$WORK/fsck-1.log" 2>&1 || die "e2fsck -fy reported an uncorrected error"
log "e2fsck -fD -y"
e2fsck -fD -y "$WORK/stripped.img" > "$WORK/fsck-2.log" 2>&1 || die "e2fsck -fD -y reported an uncorrected error"
log "e2fsck -fn (must be clean)"
if ! e2fsck -fn "$WORK/stripped.img" > "$WORK/fsck-clean.log" 2>&1; then
  cat "$WORK/fsck-clean.log" >&2
  die "the stripped image is not clean"
fi

NEW_SIZE=$(stat -c %s "$WORK/stripped.img")
NEW_BLOCKS=$(ext4_stat "$WORK/stripped.img" 'Block count')
NEW_FREE_BLOCKS=$(ext4_stat "$WORK/stripped.img" 'Free blocks')
NEW_FREE_INODES=$(ext4_stat "$WORK/stripped.img" 'Free inodes')
NEW_RAW_SHA=$(sha256sum "$WORK/stripped.img" | cut -d' ' -f1)
log "stripped: $NEW_SIZE bytes, $NEW_BLOCKS blocks, $NEW_FREE_BLOCKS free blocks, $NEW_FREE_INODES free inodes, raw sha256 $NEW_RAW_SHA"

[ "$NEW_SIZE" = "$GSI_RAW_SIZE" ] || die "image size changed: $NEW_SIZE != $GSI_RAW_SIZE"
[ "$NEW_BLOCKS" = "$BASE_BLOCKS" ] || die "block count changed: $NEW_BLOCKS != $BASE_BLOCKS"
if [ "${INJECT_MODE:-copy}" != copy ] || [ -n "${CMDS_FILE:-}" ] || [ "${INSTRUMENT:-off}" = image ]; then
  log "diagnostic variant: pins skipped (free blocks $NEW_FREE_BLOCKS, free inodes $NEW_FREE_INODES)"
elif [ -n "${STRIPPED_FREE_BLOCKS:-}" ]; then
  [ "$NEW_FREE_BLOCKS" = "$STRIPPED_FREE_BLOCKS" ] || die "free blocks $NEW_FREE_BLOCKS != expected $STRIPPED_FREE_BLOCKS"
else
  log "no pinned free-block count; recording $NEW_FREE_BLOCKS"
fi
if [ "${INJECT_MODE:-copy}" != copy ] || [ -n "${CMDS_FILE:-}" ] || [ "${INSTRUMENT:-off}" = image ]; then
  :
elif [ -n "${STRIPPED_FREE_INODES:-}" ]; then
  [ "$NEW_FREE_INODES" = "$STRIPPED_FREE_INODES" ] || die "free inodes $NEW_FREE_INODES != expected $STRIPPED_FREE_INODES"
else
  log "no pinned free-inode count; recording $NEW_FREE_INODES"
fi

log "dumping both trees for the path and content diff"
dump_tree "$WORK/base.img" "$WORK/tree-base"
tree_paths "$WORK/tree-base" > "$WORK/base.paths"
dump_tree "$WORK/stripped.img" "$WORK/tree-stripped"
tree_paths "$WORK/tree-stripped" > "$WORK/stripped.paths"

REMOVED=$(LC_ALL=C comm -23 "$WORK/base.paths" "$WORK/stripped.paths" | wc -l)
ADDED=$(LC_ALL=C comm -13 "$WORK/base.paths" "$WORK/stripped.paths" | wc -l)
log "path diff: $REMOVED removed, $ADDED added"
LC_ALL=C comm -23 "$WORK/base.paths" "$WORK/stripped.paths" > "$WORK/removed.paths"
if [ "${INJECT_MODE:-copy}" != copy ] || [ -n "${CMDS_FILE:-}" ] || [ "${INSTRUMENT:-off}" = image ]; then
  log "diagnostic variant: removed $REMOVED paths, added $ADDED (pins skipped)"
elif [ -n "${STRIPPED_PATHS_REMOVED:-}" ]; then
  [ "$REMOVED" = "$STRIPPED_PATHS_REMOVED" ] || die "removed $REMOVED paths, expected $STRIPPED_PATHS_REMOVED"
else
  log "no pinned removed-path count; recording $REMOVED"
fi
# The injected library is the one expected addition; anything else is still a failure.
ADDED_PATHS=$(LC_ALL=C comm -13 <(LC_ALL=C sort "$WORK/base.paths") <(LC_ALL=C sort "$WORK/stripped.paths") || true)
printf '%s\n' "$ADDED_PATHS" > "$WORK/added.paths"
for p in $INJECTED_RELS $INJECTED_PATHS; do grep -v -x "$p" "$WORK/added.paths" > "$WORK/tmp.paths" || true; mv "$WORK/tmp.paths" "$WORK/added.paths"; done
UNEXPECTED_ADDED=$(grep -c . "$WORK/added.paths" || true)
log "added paths: $(printf '%s' "$ADDED_PATHS" | tr '\n' ' ') (expected additions:$INJECTED_PATHS)"
[ "$UNEXPECTED_ADDED" = "0" ] || die "added $UNEXPECTED_ADDED unexpected paths beyond the injected libraries"

log "comparing the content of every surviving file"
tree_file_hashes "$WORK/tree-base" > "$WORK/base.sums"
tree_file_hashes "$WORK/tree-stripped" > "$WORK/stripped.sums"
# The injected library is not in the source, so it has nothing to compare against: drop it from
# the surviving-file comparison and check it on its own instead.
for rel in $INJECTED_RELS; do
  log "injected file sha256: $(grep -F " $rel" "$WORK/stripped.sums" | awk '{print $1}' | head -1) $rel"
  grep -v -F " $rel" "$WORK/stripped.sums" > "$WORK/stripped.sums.cmp" || true
  mv "$WORK/stripped.sums.cmp" "$WORK/stripped.sums"
done
JOINED=$(join -j2 <(LC_ALL=C sort -k2 "$WORK/base.sums") <(LC_ALL=C sort -k2 "$WORK/stripped.sums") | wc -l)
DIFFERING=$(join -j2 <(LC_ALL=C sort -k2 "$WORK/base.sums") <(LC_ALL=C sort -k2 "$WORK/stripped.sums") | awk '{ if ($2 != $3) print }' | wc -l)
BASE_FILES=$(wc -l < "$WORK/base.sums")
STRIPPED_FILES=$(wc -l < "$WORK/stripped.sums")
log "files: source $BASE_FILES, stripped $STRIPPED_FILES, compared $JOINED, differing $DIFFERING"
[ "$JOINED" = "$STRIPPED_FILES" ] || die "only $JOINED of $STRIPPED_FILES surviving files were compared"
if [ "${INJECT_MODE:-copy}" != copy ] || [ -n "${CMDS_FILE:-}" ] || [ "${INSTRUMENT:-off}" = image ]; then
  :
elif [ -n "${STRIPPED_FILES_PIN:-}" ]; then
  [ "$STRIPPED_FILES" = "$STRIPPED_FILES_PIN" ] || die "surviving files $STRIPPED_FILES != pinned $STRIPPED_FILES_PIN"
fi
# Appending the harness rc to atrace.rc is the one surviving file this build is allowed to
# change, and only when it is instrumenting. Name it in the log so the exception is visible.
if [ "${INSTRUMENT:-off}" = image ] && [ "$DIFFERING" != 0 ]; then
  DIFF_PATHS=$(join -j2 <(LC_ALL=C sort -k2 "$WORK/base.sums") <(LC_ALL=C sort -k2 "$WORK/stripped.sums") | awk '{ if ($2 != $3) print $1 }')
  OTHERS=$(printf '%s\n' "$DIFF_PATHS" | grep -v '^\./system/etc/init/atrace\.rc$' | grep -c . || true)
  log "instrument: differing files: $(printf '%s' "$DIFF_PATHS" | tr '\n' ' ')"
  [ "$OTHERS" = 0 ] || die "$OTHERS surviving files differ from the source beyond the instrumented atrace.rc"
else
  [ "$DIFFERING" = 0 ] || die "$DIFFERING surviving files differ from the source"
fi

rm -rf "$WORK/tree-base" "$WORK/tree-stripped"

log "compressing the stripped image"
rm -f "$OUT_XZ"
xz -T0 -6 -k -c "$WORK/stripped.img" > "$OUT_XZ"
OUT_SIZE=$(stat -c %s "$OUT_XZ")
OUT_SHA=$(sha256sum "$OUT_XZ" | cut -d' ' -f1)
log "asset: $(basename "$OUT_XZ") $OUT_SIZE bytes sha256 $OUT_SHA"

export GSI_ASSET_URL GSI_ASSET_SIZE GSI_ASSET_SHA256 GSI_RAW_SIZE GSI_RAW_SHA256
python3 - "$RESULT" <<PY
import json, os, sys
out = {
  "source": {
    "asset_url": os.environ["GSI_ASSET_URL"],
    "asset_size": int(os.environ["GSI_ASSET_SIZE"]),
    "asset_sha256": os.environ["GSI_ASSET_SHA256"],
    "raw_size": int(os.environ["GSI_RAW_SIZE"]),
    "raw_sha256": os.environ["GSI_RAW_SHA256"],
  },
  "strip": {
    "command_file": "$CMDS",
    "command_lines": $(wc -l < "$CMDS"),
    "debugfs_file_not_found_lines": $DEBUGFS_NOTFOUND,
  },
  "filesystem": {
    "block_size": 4096,
    "block_count": int("$NEW_BLOCKS"),
    "size_bytes": int("$NEW_SIZE"),
    "free_blocks_before": int("$BASE_FREE_BLOCKS"),
    "free_blocks_after": int("$NEW_FREE_BLOCKS"),
    "free_inodes_before": int("$BASE_FREE_INODES"),
    "free_inodes_after": int("$NEW_FREE_INODES"),
    "fsck_clean": True,
  },
  "diff": {
    "paths_removed": int("$REMOVED"),
    "paths_added": int("$ADDED"),
    "files_compared": int("$JOINED"),
    "files_differing": int("$DIFFERING"),
    "source_files": int("$BASE_FILES"),
    "stripped_files": int("$STRIPPED_FILES"),
  },
  "stripped_raw_sha256_informational": "$NEW_RAW_SHA",
  "stripped_asset": {
    "name": os.path.basename("$OUT_XZ"),
    "size": int("$OUT_SIZE"),
    "sha256": "$OUT_SHA",
  },
}
json.dump(out, open(sys.argv[1], "w"), indent=2)
print(json.dumps(out, indent=2))
PY

log "strip complete"
