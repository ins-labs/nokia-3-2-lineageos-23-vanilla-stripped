#!/usr/bin/env python3
"""Count and quote what went wrong in the flashed-image boot, from the Android log itself.

The first version of this read the kernel console, because that was the only stream in the
artifact. Logcat is now captured on every run, so the questions people actually ask (how many
ANRs, what killed system_server, which process lowmemorykiller took, which SELinux denials
mattered, whether odsign exited 1) are answered from Android's own records. Counts come first,
then the first and last verbatim line for each category and process, so a count can be checked
without reading the whole log. Kernel-console facts are kept for the events logcat cannot see,
such as init reaping a SIGKILLed zygote.
"""
import collections
import re
import sys
from pathlib import Path

out = Path(sys.argv[1])
prefix = b'HARNESS-LIVE-LOGCAT '
# Only sources that belong to the flashed image. hvc-console.log is deliberately out: it also
# carries whatever the console probe typed during the BASE VM boot, and a SystemUI fatal from
# there was counted as the image's in run 50700274242.
logcat_rel = ('guest-logcat.txt', 'logcat-image.txt')
sources = [rel for rel in logcat_rel if (out / rel).exists() and (out / rel).stat().st_size]

line_re = re.compile(r'^(\d\d-\d\d\s+\d\d:\d\d:\d\d\.\d+)\s+(\d+)\s+(\d+)\s+([VDIWEFS])\s+([^:]+):\s*(.*)$')
name_re = r'[A-Za-z0-9._:$@/-]+'
counts = collections.Counter()
first_line = {}
last_line = {}
processes = {}
seen_start = set()
seen_events = set()
logcat_lines = 0


def note(kind, proc, stamp, line, source):
    key = (kind, proc)
    counts[key] += 1
    first_line.setdefault(key, (stamp, line, source))
    last_line[key] = (stamp, line, source)


for rel in sources:
    for chunk in (out / rel).read_bytes().splitlines():
        if chunk.startswith(prefix):
            chunk = chunk[len(prefix):]
        line = chunk.decode('utf-8', 'replace').rstrip('\r')
        m = line_re.match(line)
        if not m:
            continue
        logcat_lines += 1
        stamp, pid, _tid, level, tag, msg = m.groups()
        tag = tag.strip()
        if tag == 'am_proc_start':
            start = re.match(r'\[\s*\d+\s*,\s*(\d+)\s*,\s*\d+\s*,\s*(' + name_re + r')\s*,', msg)
            if start:
                newpid, proc = start.groups()
                processes[newpid] = proc
                if proc in seen_start:
                    note('process start after prior start', proc, stamp, line, rel)
                seen_start.add(proc)
        elif tag == 'am_proc_died':
            died = re.match(r'\[\s*\d+\s*,\s*(\d+)\s*,\s*(' + name_re + r')\s*,', msg)
            if died:
                target, proc = died.groups()
                processes.setdefault(target, proc)
                if proc in ('system_server', 'zygote', 'zygote64'):
                    note('process died', proc, stamp, line, rel)
        elif tag == 'am_anr':
            event = re.match(r'\[\s*\d+\s*,\s*(\d+)\s*,\s*(' + name_re + r')\s*,', msg)
            proc = event.group(2) if event else processes.get(pid, f'pid={pid}')
            target = event.group(1) if event else pid
            processes[target] = proc
            note('ANR', proc, stamp, line, rel)
        elif tag == 'am_crash':
            event = re.match(r'\[\s*\d+\s*,\s*(\d+)\s*,\s*(' + name_re + r')\s*,', msg)
            proc = event.group(2) if event else processes.get(pid, f'pid={pid}')
            note('app crash', proc, stamp, line, rel)
        elif tag == 'ActivityManager':
            if 'ANR in ' in msg or 'Input dispatching timed out' in msg:
                proc = re.search(r'ANR in (' + name_re + r')', msg)
                note('ANR', proc.group(1) if proc else processes.get(pid, 'unattributed'), stamp, line, rel)
        elif tag == 'Watchdog':
            if 'WATCHDOG KILLING' in msg or '*** WATCHDOG' in msg:
                # A watchdog kill is system_server's own thread reporting; the pid map can be
                # stale by then, so do not attribute it to whatever last owned that pid.
                note('watchdog kill', 'system_server', stamp, line, rel)
        elif tag == 'AndroidRuntime':
            if 'FATAL EXCEPTION' in msg:
                note('fatal exception', processes.get(pid, f'pid={pid}'), stamp, line, rel)
            named = re.match(r'Process: (' + name_re + r'), PID: (\d+)', msg)
            if named:
                proc, target = named.groups()
                processes[target] = proc
                note('fatal process', proc, stamp, line, rel)
        elif tag == 'lowmemorykiller':
            kill = re.search(r"Kill '([^']+)' \((\d+)\)", msg)
            if kill:
                proc, target = kill.groups()
                processes[target] = proc
                note('lowmemorykiller kill', proc, stamp, line, rel)
        elif tag == 'odsign':
            if level in ('E', 'F') or 'exit' in msg or 'fail' in msg.lower():
                note('odsign', 'odsign', stamp, line, rel)
        elif 'avc:' in msg and 'denied' in msg:
            comm = re.search(r'comm="([^"]*)"', msg)
            path = re.search(r'(?:path|name)="([^"]*)"', msg)
            key_proc = comm.group(1) if comm else 'unknown'
            label = f'{key_proc} {path.group(1)}' if path else key_proc
            note('selinux denial', label, stamp, line, rel)

# Kernel console facts, restricted to the flashed image: the base VM's boot shares this file.
serial = out / 'serial.log'
offset_file = out / 'image-serial-offset.txt'
serial_observed = False
start = 0
if serial.exists():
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
                note('zygote SIGKILL', 'zygote', kill[1] or 'unstamped', line, 'serial.log')
                continue
            restart = re.search(r'^\[\s*([0-9]+)\.[0-9]+\].*onrestart', line)
            if restart:
                # One entry per zygote restart, not one per command the onrestart action runs.
                key = ('zygote onrestart', 'zygote', restart[1])
                if key not in seen_events:
                    seen_events.add(key)
                    note('zygote onrestart', 'zygote', restart[1] + 's', line, 'serial.log')
                continue
            helper = re.search(r'Untracked process \(pid: (\d+) name: \(crash_dump(?:32|64)?\)', line)
            if helper:
                stamp = re.match(r'^\[\s*([0-9]+\.[0-9]+)\]', line)
                note('crash helper', 'crash_dump', stamp[1] if stamp else 'unstamped', line, 'serial.log')

# A FATAL EXCEPTION is printed before the Process: line names the process, so fold the pid-keyed
# entry into the named one once the name is known.
for key in [k for k in list(counts) if k[0] == 'fatal exception' and k[1].startswith('pid=')]:
    pid = key[1][4:]
    proc = processes.get(pid)
    if not proc:
        continue
    target = ('fatal exception', proc)
    counts[target] += counts[key]
    first_line.setdefault(target, first_line[key])
    last_line[target] = last_line[key]
    del counts[key]; first_line.pop(key, None); last_line.pop(key, None)

order = ['ANR', 'app crash', 'fatal exception', 'fatal process', 'watchdog kill', 'process died', 'odsign',
         'lowmemorykiller kill', 'selinux denial', 'process start after prior start',
         'zygote SIGKILL', 'zygote onrestart', 'crash helper']
lines = ['# stability digest: flashed-image phase only', '']
gate_file = out / 'stream-gate.state'
gate = gate_file.read_text().strip() if gate_file.exists() else \
    'stream-gate host=unknown guest=unknown restarts=unknown not_checked'
lines.append(f'log streams: {gate}')
if 'guest=live' not in gate or 'host=live' not in gate:
    lines.append('WARNING: this digest was taken with a log stream that was not proven live;'
                 ' "not observed" here may mean "not recorded"')
mult_file = out / 'hw-timeout-multiplier.txt'
mult = mult_file.read_text().strip() if mult_file.exists() else 'unknown'
lines.append(f'hw_timeout_multiplier={mult}'
             + ('' if mult in ('1', 'unknown') else
                ' (lab setting for this VM only: every timeout in this digest is multiplied, so a'
                ' pass under it is not a real-hardware pass)'))
if sources:
    lines.append(f'logcat sources: {", ".join(sources)} ({logcat_lines} parsed lines)')
else:
    lines.append('logcat sources: none observed, so nothing here is read from the Android log')
if serial_observed:
    lines.append(f'serial source: serial.log after byte {start} of the flash boundary')
elif serial.exists():
    lines.append('serial source: serial.log read from byte 0 because the flash boundary is unknown, so these counts may include the base VM')
else:
    lines.append('serial source: none observed')
lines.append('logcat timestamps are the guest logcat clock; a line older than the run came from the buffer the guest replayed')
lines.append('')
lines.append('## counts')
if counts:
    shown = 0
    for kind in order:
        for (k, proc), n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0][1])):
            if k == kind:
                if shown >= 40:
                    lines.append(f'... {len(counts) - 40} more category/process pairs in this digest only as counts, see the log')
                    break
                lines.append(f'{kind}\t{proc}\t{n}')
                shown += 1
        if shown >= 40:
            break
else:
    lines.append('nothing observed')
lines.append('')
lines.append('## lines')
for kind in order:
    keys = sorted([k for k in counts if k[0] == kind], key=lambda k: -counts[k])
    for key in keys[:15]:
        stamp, line, source = first_line[key]
        lines.append(f'{kind}\t{key[1]}\tcount={counts[key]}\tsource={source}')
        lines.append(f'  first: {line}')
        if counts[key] > 1:
            stamp, line, source = last_line[key]
            lines.append(f'  last:  {line}')
for kind in order:
    if not any(k[0] == kind for k in counts):
        lines.append(f'{kind}\tnot observed')

text = '\n'.join(lines) + '\n'
(out / 'stability-digest.txt').write_text(text)
sys.stdout.write(text)
