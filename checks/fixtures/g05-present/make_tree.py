#!/usr/bin/env python3
"""Materialise a small tree for CHK-G05-PRESENT's proof: one case, one tree.

  usage: checks/fixtures/g05-present/make_tree.py <dir> <case>

Cases: pass-workflow, vndk-default-off, vndk-unwired, vndk-not-applied, inject-default-off,
inject-not-wired, statsd-broad, ldpath-broad, rc-unused, missing-workflow.
"""
import sys
from pathlib import Path

WORKFLOW = """name: harness
on:
  workflow_dispatch:
    inputs:
      inject_mode:
        description: "copy = the two statsd libraries"
        type: choice
        options: ["copy", "all", "symlink", "off"]
        default: {inject_default}
      vndk:
        description: "34 = pin ro.vndk.version=34"
        default: "{vndk_default}"
jobs:
  pass:
    runs-on: ubuntu-latest
    steps:
      - name: Run the pass
        env:
          VNDK_VERSION: {vndk_wire}
          INJECT_MODE: {inject_wire}
        run: ./scripts/run-pass.sh control /mnt/base.img full
"""

STRIP = """#!/usr/bin/env bash
# the strip
{inject_mode_line}
INJECT_LIBS="{libs}"
if [ "$INJECT_MODE" = off ]; then exit 0; fi
"""

PASS = """#!/usr/bin/env bash
# the pass
{applied}
"""

LIB = """#!/usr/bin/env bash
# the console instrumentation
vendor_inject_harness() {{
  src="$HERE/{vendor}"
  for f in zz-harness-serial.rc; do
    debugfs -w -R "write $src/$f /etc/init/$f" "$img"
  done
}}
"""

RC = """# the vendor rc the pass installs
on init
    export LD_LIBRARY_PATH {ldpath}

service harness-ident /system/bin/sh /vendor/etc/harness-ident.sh
    class core
"""

APPLIED = """if [ -n "${VNDK_VERSION:-}" ] && [ "$VNDK_VERSION" != off ]; then
  awk -v v="$VNDK_VERSION" 'BEGIN{done=0} /^ro\\.vndk\\.version=/{print "ro.vndk.version=" v; done=1; next} {print} END{if(!done) print "ro.vndk.version=" v}' \\
    "$OUT/vendor-prop.orig" > "$OUT/vendor-prop.new"
fi"""


def build(case, root):
    vndk_default = "34"
    inject_default = "copy"
    vndk_wire = "${{ inputs.vndk }}"
    inject_wire = "${{ inputs.inject_mode }}"
    inject_mode_line = 'INJECT_MODE="${INJECT_MODE:-copy}"'
    libs = "libstatspull.so libstatssocket.so"
    ldpath = "/apex/com.android.os.statsd/lib64"
    applied = APPLIED
    vendor = "harness-vendor"
    workflow = True

    if case == "vndk-default-off":
        vndk_default = "off"
    elif case == "vndk-unwired":
        vndk_wire = "34"
    elif case == "vndk-not-applied":
        applied = ': "${VNDK_VERSION:-}"'
    elif case == "inject-default-off":
        inject_default = "off"
    elif case == "inject-not-wired":
        inject_wire = "copy"
    elif case == "statsd-broad":
        libs = "libstatspull.so libstatssocket.so libc.so"
    elif case == "ldpath-broad":
        ldpath = "/apex/com.android.os.statsd/lib64:/apex/com.android.runtime/lib64"
    elif case == "rc-unused":
        vendor = "elsewhere"
    elif case == "missing-workflow":
        workflow = False
    elif case != "pass-workflow":
        raise SystemExit(f"unknown case {case!r}")

    root = Path(root)
    (root / "scripts/harness-vendor").mkdir(parents=True, exist_ok=True)
    (root / ".github/workflows").mkdir(parents=True, exist_ok=True)
    if workflow:
        (root / ".github/workflows/harness.yml").write_text(WORKFLOW.format(
            inject_default=inject_default, vndk_default=vndk_default,
            vndk_wire=vndk_wire, inject_wire=inject_wire))
    (root / "scripts/strip.sh").write_text(STRIP.format(inject_mode_line=inject_mode_line,
                                                        libs=libs))
    (root / "scripts/run-pass.sh").write_text(PASS.format(applied=applied))
    (root / "scripts/lib.sh").write_text(LIB.format(vendor=vendor))
    (root / "scripts/harness-vendor/zz-harness-serial.rc").write_text(RC.format(ldpath=ldpath))
    return root


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    print(build(sys.argv[2], sys.argv[1]))
