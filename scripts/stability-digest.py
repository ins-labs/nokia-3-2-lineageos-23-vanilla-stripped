#!/usr/bin/env python3
"""Name every ANR, watchdog kill, crash and zygote/system_server restart the lane observed.

The artifact could not answer the stability question it exists for: when guest logcat ships
over hvc1 it never lands in the console log, so the published log for a run held no ANR and
no Watchdog line. This reads whichever logcat sources the lane actually produced plus the
flashed-image part of the serial log, and writes a digest that names the process and the
timestamp for every line it counts. Missing evidence is reported as unobserved, never as zero.
"""
import collections
import re
import sys
from pathlib import Path

out = Path(sys.argv[1])
prefix = b'HARNESS-LIVE-LOGCAT '
logcat_rel = ('guest-logcat.txt', 'logcat-image.txt', 'guest-logcat-private/hvc-console.log', 'hvc-console.log')
sources = [rel for rel in logcat_rel if (out / rel).exists() and (out / rel).stat().st_size]

line_re = re.compile(r'^(\d\d-\d\d\s+\d\d:\d\d:\d\d\.\d+)\s+(\d+)\s+(\d+)\s+([VDIWEFS])\s+([^:]+):\s*(.*)$')
name_re = r'[A-Za-z0-9._:$@/-]+'
incidents = []
counts = collections.Counter()
seen_events = set()
processes = {}
seen_start = set()
logcat_lines = 0

def add(kind, proc, pid, stamp, source, detail=''):
    key = (kind, proc, pid, stamp)
    if kind != 'init onrestart' and key in seen_events:
        return
    seen_events.add(key)
    counts[kind] += 1
    incidents.append(dict(kind=kind, process=proc, pid=pid, guest_time=stamp, source=source, detail=detail))

for rel in sources:
    raw = (out / rel).read_bytes()
    for chunk in raw.splitlines():
        if chunk.startswith(prefix):
            chunk = chunk[len(prefix):]
        line = chunk.decode('utf-8', 'replace').rstrip('\r')
        m = line_re.match(line)
        if not m:
            continue
        logcat_lines += 1
        stamp, pid, _tid, _level, tag, msg = m.groups()
        tag = tag.strip()
        if tag == 'am_proc_start':
            start = re.match(r'\[\s*\d+\s*,\s*(\d+)\s*,\s*\d+\s*,\s*(' + name_re + r')\s*,', msg)
            if start:
                newpid, proc = start.groups()
                processes[newpid] = proc
                if proc in seen_start:
                    add('restart', proc, newpid, stamp, rel)
                seen_start.add(proc)
        elif tag in ('am_anr', 'am_crash'):
            event = re.match(r'\[\s*\d+\s*,\s*(\d+)\s*,\s*(' + name_re + r')\s*,', msg)
            if event:
                target, proc = event.groups()
                processes[target] = proc
                add('ANR' if tag == 'am_anr' else 'crash', proc, target, stamp, rel)
        elif tag == 'am_proc_died':
            died = re.match(r'\[\s*\d+\s*,\s*(\d+)\s*,\s*(' + name_re + r')\s*,', msg)
            if died:
                target, proc = died.groups()
                processes.setdefault(target, proc)
                if proc in ('system_server', 'zygote', 'zygote64'):
                    add('died', proc, target, stamp, rel)
        elif tag == 'Watchdog' and 'WATCHDOG KILLING SYSTEM PROCESS' in msg:
            add('watchdog kill', processes.get(pid, 'system_server'), pid, stamp, rel, msg[:120])
        elif tag == 'AndroidRuntime':
            named = re.match(r'Process: (' + name_re + r'), PID: (\d+)', msg)
            if named:
                proc, target = named.groups()
                processes[target] = proc
                add('fatal', proc, target, stamp, rel)

# Serial-side facts, restricted to the flashed image: the base VM's boots share this file.
serial = out / 'serial.log'
offset_file = out / 'image-serial-offset.txt'
serial_observed = False
if serial.exists():
    start = 0
    if offset_file.exists():
        try:
            start = int(offset_file.read_text().strip() or 0)
        except ValueError:
            start = 0
    body = serial.read_bytes()[start:]
    if body:
        serial_observed = True
        for chunk in body.splitlines():
            line = chunk.decode('utf-8', 'replace').rstrip('\r')
            kill = re.search(r"^(?:\[\s*([0-9]+\.[0-9]+)\])?.* Service 'zygote' \(pid (\d+)\) received SIGKILL", line)
            if kill:
                add('zygote SIGKILL', 'zygote', kill[2], kill[1] or 'unstamped', 'serial.log')
                continue
            restart = re.search(r'^\[\s*([0-9]+)\.[0-9]+\].*onrestart', line)
            if restart:
                # One line per zygote restart, not one per command the onrestart action runs.
                add('zygote onrestart', 'zygote', '', restart[1] + 's', 'serial.log')
                continue
            helper = re.search(r'Untracked process \(pid: (\d+) name: \(crash_dump(?:32|64)?\)', line)
            if helper:
                stamp = re.match(r'^\[\s*([0-9]+\.[0-9]+)\]', line)
                add('crash helper', 'crash_dump', helper[1], stamp[1] if stamp else 'unstamped', 'serial.log')

lines = []
lines.append('# stability digest: flashed-image phase only')
lines.append('logcat sources: ' + (', '.join(f'{rel}' for rel in sources) + f' ({logcat_lines} parsed lines)' if sources
                                   else 'none observed (no ANR, watchdog or crash line can be read from this lane)'))
if serial_observed:
    lines.append(f'serial source: serial.log after byte {start} of the flash boundary')
elif serial.exists():
    lines.append('serial source: serial.log read from byte 0 because the flash boundary is unknown, so these counts may include the base VM')
else:
    lines.append('serial source: none observed')
lines.append('logcat timestamps are the guest wall clock; a line older than the run came from the buffer the guest replayed')
order = ['ANR', 'crash', 'fatal', 'watchdog kill', 'zygote SIGKILL', 'zygote onrestart', 'died', 'restart', 'crash helper']
lines.append('counts: ' + (', '.join(f'{kind}={counts[kind]}' for kind in order if counts[kind]) or 'nothing observed'))
for kind in order:
    for item in incidents:
        if item['kind'] != kind:
            continue
        detail = f" {item['detail']}" if item['detail'] else ''
        lines.append(f"{kind}\t{item['process']}\tpid={item['pid']}\tguest_time={item['guest_time']}\tsource={item['source']}{detail}")
for kind in order:
    if not counts[kind]:
        lines.append(f'{kind}\tnot observed')
text = '\n'.join(lines) + '\n'
(out / 'stability-digest.txt').write_text(text)
sys.stdout.write(text)
