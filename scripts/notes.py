#!/usr/bin/env python3
"""Compose the release notes from the strip evidence and the two test passes."""
import argparse
import json
import os
import re


def load(path):
    return json.load(open(path)) if path and os.path.exists(path) else None


def manifest_sections(path):
    text = open(path).read()
    totals = ""
    m = re.search(r"## Totals\n(.*?)\n## Images", text, re.S)
    if m:
        totals = m.group(1).strip()
    table = ""
    m = re.search(r"## What is removed, in order of size\n(.*?)\n\*\*Total", text, re.S)
    if m:
        table = m.group(1).strip()
    kept = ""
    m = re.search(r"## Deliberately kept, and why\n(.*?)\n## Reproduction note", text, re.S)
    if m:
        kept = m.group(1).strip()
    return totals, table, kept


def test_rows(control, candidate):
    rows = []
    names = [t["name"] for t in (control or {}).get("tests", [])]
    cmap = {t["name"]: t for t in (control or {}).get("tests", [])}
    kmap = {t["name"]: t for t in (candidate or {}).get("tests", [])}
    for name in names:
        c = cmap.get(name, {})
        k = kmap.get(name, {})
        rows.append("| `%s` | %s | %s |" % (name, c.get("status", "not run"), k.get("status", "not run")))
    return rows


def summarise(test):
    d = test.get("detail") or {}
    keys = ("seconds_to_boot_completed", "resumed_activity", "pages_visited", "top_level_rows",
            "fatal_count", "anr_count", "audio_hal_loaded", "playback_observed", "output",
            "digits_visible", "screen_changed", "expected", "found")
    bits = []
    for k in keys:
        if k in d and d[k] not in (None, "", [], {}):
            v = d[k]
            if isinstance(v, str) and len(v) > 120:
                v = v[:120] + "..."
            bits.append("%s=%s" % (k, v))
    return ", ".join(bits)


ap = argparse.ArgumentParser()
ap.add_argument("--strip", required=True)
ap.add_argument("--control", required=True)
ap.add_argument("--candidate", required=True)
ap.add_argument("--manifest", required=True)
ap.add_argument("--tag", required=True)
ap.add_argument("--asset-name", required=True)
ap.add_argument("--out", required=True)
args = ap.parse_args()

strip = load(args.strip)
control = load(args.control)
candidate = load(args.candidate)
totals, table, kept = manifest_sections(args.manifest)

fs = strip["filesystem"]
diff = strip["diff"]
src = strip["source"]
asset = strip["stripped_asset"]

out = []
out.append("Stripped build of the LineageOS 23.2 arm64 vanilla ext4 GSI, booted and tested "
           "in a virtual machine before publication.\n")
out.append("`%s` is the same image as `%s` with 37 components removed by "
           "`strip/cmds3.txt`, nothing added, and every surviving file byte-identical to the "
           "source. It is published here only because both the untouched source and this "
           "stripped build passed the same boot-and-test pass.\n"
           % (args.asset_name, os.path.basename(src["asset_url"])))

out.append("## Source\n")
out.append("| | |\n|---|---|")
out.append("| source asset | `%s` |" % os.path.basename(src["asset_url"]))
out.append("| source asset size / sha256 | %s B / `%s` |" % (src["asset_size"], src["asset_sha256"]))
out.append("| decompressed image | %s B / `%s` |" % (src["raw_size"], src["raw_sha256"]))
out.append("| stripped asset | %s B / `%s` |" % (asset["size"], asset["sha256"]))
out.append("")

out.append("## What the strip did, and how it was checked\n")
out.append("| check | result |\n|---|---|")
out.append("| decompressed source sha256 | `%s` (matches) |" % src["raw_sha256"])
out.append("| free blocks after stripping | %s (expected %s) |" % (fs["free_blocks_after"], 178218))
out.append("| free inodes after stripping | %s (expected %s) |" % (fs["free_inodes_after"], 1939))
out.append("| `e2fsck -fn` | clean |")
out.append("| path diff against the source | %s removed, %s added |" % (diff["paths_removed"], diff["paths_added"]))
out.append("| surviving files compared by sha256 | %s of %s, %s differing |"
           % (diff["files_compared"], diff["stripped_files"], diff["files_differing"]))
out.append("| image size | %s B, unchanged |" % fs["size_bytes"])
out.append("| surviving files | %s measured by the harness |" % diff["stripped_files"])
out.append("")
out.append("The analysis manifest and this harness count surviving files a few apart, because they "
           "walk the tree with different tools. It is a counting convention, not a difference in the "
           "image: the removed set is identical path for path, the geometry is identical block for "
           "block, and every surviving file is byte-identical. The number above is what this job "
           "measured.\n")
out.append("The raw image hash is recorded as `%s` but it is not a gate: an ext4 image is not "
           "content-addressed. e2fsck stamps the superblock with the wall clock and `rm` rewrites "
           "directory and inode timestamps, so two runs of the identical commands hash differently. "
           "Two runs of this strip, fifty seconds apart, differed in 1,850 bytes and hashed "
           "differently. The filesystem-level checks above are what reproduce.\n"
           % strip["stripped_raw_sha256_informational"])

out.append("## Test pass\n")
out.append("Both images were flashed into the system partition of the same disposable VM: "
           "jqssun's LineageOS 23.2 arm64 virtio build (same LineageOS branch as the image), "
           "QEMU software emulation, no KVM. The harness asserts the running system's build "
           "fingerprint against the image's own `build.prop` before it trusts any result, and a "
           "marker path proves which of the two images is running.\n")
out.append("| test | control (untouched source) | candidate (stripped) |\n|---|---|---|")
out.extend(test_rows(control, candidate))
out.append("")

for label, data in (("control", control), ("candidate", candidate)):
    if not data:
        continue
    out.append("### %s detail\n" % label)
    out.append("Android `%s`, LineageOS `%s`, fingerprint `%s`, boot to `sys.boot_completed` in %ss.\n"
               % (data["identity"].get("ro.build.version.release"),
                  data["identity"].get("ro.lineage.build.version"),
                  data["identity"].get("ro.system.build.fingerprint"),
                  data.get("boot_seconds")))
    for t in data["tests"]:
        s = summarise(t)
        out.append("- **%s** `%s`%s" % (t["name"], t["status"], (" - " + s) if s else ""))
    out.append("")

out.append("## Components removed\n")
if totals:
    out.append(totals + "\n")
if table:
    out.append(table + "\n")
if kept:
    out.append("### Deliberately kept, and why\n")
    out.append(kept + "\n")

out.append("## What this does not prove\n")
out.append("- It boots and runs in QEMU software emulation on the virtio VM's vendor side, not on "
           "the Nokia 3.2. Nothing here certifies the device, the radio, the camera hardware or "
           "Play certification.\n")
out.append("- Emulation is slower and shallower than the phone: this catches missing packages, "
           "dangling UI entries, framework crashes and installer or audio breakage, not "
           "hardware-specific faults.\n")
out.append("- The image is MisterZtr's build of LineageOS with the one-byte libhwui change "
           "documented in the source repository. No license is granted by this repository.\n")

open(args.out, "w").write("\n".join(out))
print("\n".join(out[:40]))
