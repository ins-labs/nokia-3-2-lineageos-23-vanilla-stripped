#!/usr/bin/env python3
"""Keep the guest's full logcat: always in the artifact and the live feed, opt-in to Loki.

The guest writes every buffer in threadtime format to hvc1 (harness-live-logcat.sh) and QEMU
logs that stream to hvc-console.log. This copies each line verbatim into guest-logcat.txt so the
run artifact and the live feed carry the Android log on every run, counts the incidents the
digest names, and pushes to Loki only when a Grafana endpoint and token are configured. A push
that is off or refused never stops the local capture: the artifact is the evidence of record.
"""
import base64
import collections
import json
import os
from pathlib import Path
import re
import sys
import time
from urllib import request, parse, error

out = Path(sys.argv[1]); run = sys.argv[2]; variant = sys.argv[3]
# vm.sh keeps the console log in a private directory only when the Loki push is on, because the
# push reads logcat out of it; without the push the same file sits at the run root. Follow the
# same rule here or the collector watches a path nothing writes.
private = os.environ.get('GUEST_LOGCAT_LOKI') == 'on'
source = (out / 'guest-logcat-private' if private else out) / 'hvc-console.log'
stop = out / 'live-state' / 'stop-guest-logcat'
status = out / 'guest-logcat-status.txt'; summary = out / 'guest-logcat-counts.txt'
verbatim = out / 'guest-logcat.txt'
incidents = out / 'guest-logcat-incidents.jsonl'
incidents.touch(); verbatim.touch()
labels = dict(job='rom-harness', run_id=run, variant=variant, source='guest-logcat', stage='image')

push_off = ''
url = os.environ.get('LOKI_URL', '').rstrip('/')
user, secret = os.getenv('LOKI_USER', ''), os.getenv('LOKI_TOKEN', '')
parts = parse.urlsplit(url)
if not url:
    push_off = 'no Loki endpoint configured'
elif parts.scheme != 'https' or not (parts.hostname or '').endswith('.grafana.net') or parts.username or parts.password or parts.query or parts.fragment or parts.path not in ('', '/loki/api/v1/push'):
    push_off = 'Loki endpoint is not a Grafana Cloud HTTPS push URL'
elif not user or not secret:
    push_off = 'missing LOKI_USER or LOKI_TOKEN'
if not push_off and not parts.path:
    url += '/loki/api/v1/push'

class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

opener = request.build_opener(NoRedirect)
auth = 'Basic ' + base64.b64encode(f'{user}:{secret}'.encode()).decode()
counts = collections.Counter(); processes = {}; seen_processes = set()
offset = 0; last_ts = 0; pending = []; sent = 0; captured = 0; status_code = None
disabled = bool(push_off)
line_re = re.compile(r'^(\d\d-\d\d\s+\d\d:\d\d:\d\d\.\d+)\s+(\d+)\s+(\d+)\s+([VDIWEFS])\s+([^:]+):\s*(.*)$')
name_re = r'[A-Za-z0-9._:$@/-]+'

def incident(kind, proc, task_pid, stamp):
    record = dict(kind=kind, process=proc, pid=task_pid, guest_logcat_time=stamp, run_id=run)
    with incidents.open('a') as stream:
        print(json.dumps(record), file=stream)

def count(line, stamp):
    m = line_re.match(line)
    if not m:
        return
    _stamp, pid, _tid, level, tag, msg = m.groups(); tag = tag.strip()
    start = re.match(r'\[\s*\d+\s*,\s*(\d+)\s*,\s*\d+\s*,\s*(' + name_re + r')\s*,', msg) if tag == 'am_proc_start' else None
    if start:
        newpid, proc = start.groups()
        if proc in seen_processes:
            counts['process start after prior start', proc] += 1
            if proc in ('zygote', 'zygote64', 'system_server'):
                incident('process start after prior start', proc, newpid, stamp)
        seen_processes.add(proc); processes[newpid] = proc
    event = re.match(r'\[\s*\d+\s*,\s*(\d+)\s*,\s*(' + name_re + r')\s*,', msg) if tag in ('am_anr', 'am_crash') else None
    if event:
        target_pid, proc = event.groups(); processes[target_pid] = proc
        kind = 'ANR' if tag == 'am_anr' else 'crash'
        counts[kind, proc] += 1
        incident(kind, proc, target_pid, stamp)
    named = re.match(r'Process: (' + name_re + r'), PID: (\d+)', msg) if tag == 'AndroidRuntime' else None
    if named:
        proc, target_pid = named.groups(); processes[target_pid] = proc
    if tag == 'Watchdog' and 'WATCHDOG KILLING SYSTEM PROCESS' in msg:
        counts['framework watchdog kill report', 'system_server'] += 1
        incident('framework watchdog kill report', 'system_server', pid, stamp)
    if level in ('E', 'F'):
        counts['E/F line', processes.get(pid, f'unknown(pid={pid},tag={tag[:80]})')] += 1
    died = re.match(r'\[\s*\d+\s*,\s*(\d+)\s*,', msg) if tag == 'am_proc_died' else None
    if died:
        processes.pop(died[1], None)

def write_summary():
    head = f'captured={captured} sent={sent} queued={len(pending)}; last_push={status_code}'
    if push_off:
        head += f'; push off: {push_off}'
    text = head + '\n'
    text += '\n'.join(f'{category}\t{process}\t{n}' for (category, process), n in sorted(counts.items())) + '\n'
    tmp = summary.with_suffix('.tmp'); tmp.write_text(text); tmp.replace(summary)

last_report = 0
with verbatim.open('a') as copy:
    while True:
        at_end = not source.exists()
        if source.exists() and len(pending) < 2000:
            with source.open('rb') as stream:
                if source.stat().st_size < offset:
                    offset = 0
                stream.seek(offset)
                for _ in range(1200):
                    raw = stream.readline()
                    if not raw.endswith(b'\n'):
                        at_end = True
                        break
                    offset = stream.tell()
                    if not raw.startswith(b'HARNESS-LIVE-LOGCAT '):
                        continue
                    line = raw[len(b'HARNESS-LIVE-LOGCAT '):].decode(errors='replace').rstrip('\r\n')
                    copy.write(line + '\n')
                    captured += 1
                    found = line_re.match(line)
                    count(line, found.group(1) if found else '')
                    if not disabled:
                        last_ts = max(last_ts + 1, time.time_ns())
                        pending.append((str(last_ts), line))
        copy.flush()
        if pending:
            batch = pending[:200]
            body = json.dumps({'streams':[{'stream':labels,'values':batch}]}).encode()
            req = request.Request(url, body, {'Content-Type':'application/json','Authorization':auth})
            try:
                with opener.open(req, timeout=4) as resp:
                    status_code = resp.status
                del pending[:len(batch)]; sent += len(batch)
            except error.HTTPError as exc:
                status_code = exc.code
                if exc.code in (301, 302, 303, 307, 308, 400, 401, 403, 404, 413):
                    disabled = True
                    pending.clear()
                    push_off = f'HTTP {exc.code}'
                    status.write_text(f'Loki push disabled: HTTP {exc.code}; local capture continues in guest-logcat.txt\n')
            except (OSError, error.URLError):
                status_code = 'unreachable'
        if time.monotonic() - last_report >= 5 or stop.exists():
            write_summary(); last_report = time.monotonic()
        if stop.exists() and ((at_end and not pending) or (pending and status_code not in (200, 204))):
            break
        time.sleep(0.2 if pending and status_code in (200, 204) else 2)
if push_off:
    status.write_text(f'Loki push off: {push_off}; captured={captured} lines in guest-logcat.txt\n')
else:
    status.write_text(f'Loki stopped: captured={captured} sent={sent} captured_not_sent={captured - sent} last_push={status_code}\n')
