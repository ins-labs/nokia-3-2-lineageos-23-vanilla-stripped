#!/usr/bin/env python3
"""Summarize only the flashed-image phase. Missing observations are not zero."""
import collections
import re
import sys
from pathlib import Path

out = Path(sys.argv[1])
serial_path = out / "serial.log"
marker_path = out / "image-serial-offset.txt"
if not serial_path.exists() or not marker_path.exists():
    print("stability: image phase unavailable; system_server restarts=unmeasured; crash dumps=unmeasured; boot_completed=unmeasured")
    sys.exit(0)
with serial_path.open("rb") as serial:
    serial.seek(int(marker_path.read_text().strip()))
    lines = serial.read().decode(errors="replace").splitlines()
try:
    milestones = (out / "milestones.txt").read_text(errors="replace")
except OSError:
    milestones = ""
boot = re.search(r"\bimage-boot_completed after (\d+)s, evidence=(\w+)", milestones)
boot_time = f"{boot[1]}s ({boot[2]})" if boot else "not observed"
seen_real_pid = None
seen_samples = 0
restarts = 0
epoch = 0
helpers = set()
targets = collections.defaultdict(set)
zygote = 0
for line in lines:
    if re.search(r"\[\s*0\.0+\].*Booting Linux on physical CPU", line):
        epoch += 1
    if re.search(r" Service 'zygote' \(pid \d+\) received SIGKILL", line):
        zygote += 1
    sample = re.search(r"^HARNESS-STABILITY system_server=(\d+|none) uptime=\d+\s*$", line)
    if sample:
        current = sample[1]
        if current != "none":
            seen_samples += 1
            identity = (epoch, current)
            if seen_real_pid is not None and identity != seen_real_pid:
                restarts += 1
            seen_real_pid = identity
    helper = re.search(r"Untracked process \(pid: (\d+) name: \(crash_dump(?:32|64)?\)", line)
    if helper:
        helpers.add((epoch, helper[1]))
    target = re.search(r"^HARNESS-CRASH helper=(\d+) process=([\w.:+@/-]+)\s*$", line)
    if target:
        ident = (epoch, target[1])
        helpers.add(ident)
        targets[ident].add(target[2])
names = collections.Counter(next(iter(targets[h])) if len(targets[h]) == 1 else "unattributed" for h in helpers)
by_name = ", ".join(f"{name}={count}" for name, count in sorted(names.items())) or "none observed"
restart_stat = f"{restarts} observed lower bound" if seen_samples else "unmeasured"
print(f"stability: boot_completed={boot_time}; system_server restarts={restart_stat}; zygote SIGKILLs={zygote}; crash dumps={len(helpers)} ({by_name})")
