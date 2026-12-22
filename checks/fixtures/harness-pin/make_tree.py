#!/usr/bin/env python3
"""Materialise a small tree for CHK-HARNESS-PIN's proof: one case, one tree.

The check reads a whole tree (the record plus its consumers), so each case is a tree that breaks
exactly one thing A11 names, or leaves out the thing that would decide it. The trees are built
here rather than committed so the difference between a passing tree and a refusing one is one
line you can read.

  usage: checks/fixtures/harness-pin/make_tree.py <dir> <case>

Cases: pass-baseline, sha-drift, url-drift, missing-triple, duplicate-key, version-drift,
unpinned-input, not-sourced, no-baseline.
"""
import sys
from pathlib import Path

SHA_A = "a" * 64
SHA_B = "b" * 64
SHA_OTHER = "c" * 64

PINS = """# the record
GSI_ASSET_URL="https://example.invalid/releases/system.img.xz"
GSI_ASSET_SIZE=962242344
GSI_ASSET_SHA256={sha_a}
FIRMWARE_DEB_URL="http://example.invalid/pool/fw_2024.02-2ubuntu0.10_all.deb"
FIRMWARE_DEB_SIZE=4114848
FIRMWARE_DEB_SHA256={sha_b}
FIRMWARE_VERSION=2024.02-2ubuntu0.10
"""

HARNESS = """name: harness
on:
  workflow_dispatch:
    inputs:
      firmware_pin:
        description: "pin the firmware"
        default: "{default}"
jobs:
  pass:
    runs-on: ubuntu-latest
    steps:
      - name: Materialize
        run: |
          set -euo pipefail
          source scripts/pins.env
          echo "$GSI_ASSET_SHA256  system.img.xz" | sha256sum -c -
      - name: Firmware
        env:
          FIRMWARE_PIN: ${{{{ inputs.firmware_pin }}}}
        run: |
          if [ -n "${{FIRMWARE_PIN:-}}" ]; then
            url="{firmware_url}"
            curl -fL --retry 3 -o /tmp/fw.deb "$url"
          fi
      - name: Drift
        run: echo {drift}
"""

BOOT_TEST = """name: boot-test
on:
  workflow_dispatch:
jobs:
  boot:
    runs-on: ubuntu-24.04
    steps:
      - name: Materialize
        run: |
          set -euo pipefail
          source scripts/pins.env
          echo "$GSI_ASSET_SHA256"
"""

RUN_PASS = """#!/usr/bin/env bash
# the pass
source ./pins.env
: "$GSI_ASSET_SIZE"
{extra}
"""

STRIP = """#!/usr/bin/env bash
# the strip
source ./pins.env
: "$GSI_ASSET_SHA256"
"""

FIRMWARE_URL = "http://example.invalid/pool/fw_${FIRMWARE_PIN}_all.deb"


def build(case, root):
    default = "2024.02-2ubuntu0.10"
    drift = '""'
    pins = PINS.format(sha_a=SHA_A, sha_b=SHA_B)
    firmware_url = FIRMWARE_URL
    run_pass_extra = ""
    harness_extra = ""
    boot_extra = ""

    if case == "sha-drift":
        drift = f"'{SHA_OTHER}'"
    elif case == "url-drift":
        firmware_url = "https://example.invalid/releases/other.img.xz"
    elif case == "missing-triple":
        pins = pins.replace("GSI_ASSET_SIZE=962242344\n", "")
    elif case == "duplicate-key":
        pins = pins.replace("GSI_ASSET_SIZE=962242344\n",
                            "GSI_ASSET_SIZE=962242344\nGSI_ASSET_SIZE=962242345\n")
    elif case == "version-drift":
        default = "2024.02-3ubuntu9"
        firmware_url = "http://example.invalid/pool/fw_${FIRMWARE_PIN}_all.deb"
    elif case == "unpinned-input":
        default = ""
    elif case == "not-sourced":
        run_pass_extra = ': "$FIRMWARE_DEB_SIZE"'
    elif case in ("pass-baseline", "no-baseline"):
        pass
    else:
        raise SystemExit(f"unknown case {case!r}")

    root = Path(root)
    (root / "scripts").mkdir(parents=True, exist_ok=True)
    (root / ".github/workflows").mkdir(parents=True, exist_ok=True)
    if case != "no-baseline":
        (root / "scripts/pins.env").write_text(pins)
    (root / ".github/workflows/harness.yml").write_text(
        HARNESS.format(default=default, firmware_url=firmware_url, drift=drift) + harness_extra)
    (root / ".github/workflows/boot-test.yml").write_text(BOOT_TEST + boot_extra)
    if case == "not-sourced":
        run_pass = RUN_PASS.format(extra=run_pass_extra).replace("source ./pins.env\n", "")
    else:
        run_pass = RUN_PASS.format(extra=run_pass_extra)
    (root / "scripts/run-pass.sh").write_text(run_pass)
    (root / "scripts/strip.sh").write_text(STRIP)
    for name in ("run-pass.sh", "strip.sh"):
        (root / "scripts" / name).chmod(0o755)
    return root


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    print(build(sys.argv[2], sys.argv[1]))
