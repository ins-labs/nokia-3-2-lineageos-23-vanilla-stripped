#!/usr/bin/env python3
"""Ship only opt-in guest logcat records; preserve ordering and report delivery gaps."""
import base64
import collections
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sys
import time
from urllib import request, parse, error

out = Path(sys.argv[1]); run = sys.argv[2]; variant = sys.argv[3]
source = out / 'guest-logcat-private' / 'hvc-console.log'; stop = out / 'live-state' / 'stop-guest-logcat'
status = out / 'guest-logcat-status.txt'; summary = out / 'guest-logcat-counts.txt'
incidents = out / 'guest-logcat-incidents.jsonl'
incidents.touch()
labels = dict(job='rom-harness', run_id=run, variant=variant, source='guest-logcat', stage='image')
url = os.environ.get('LOKI_URL', '').rstrip('/')
parts = parse.urlsplit(url)
if parts.scheme != 'https' or not (parts.hostname or '').endswith('.grafana.net') or parts.username or parts.password or parts.query or parts.fragment or parts.path not in ('', '/loki/api/v1/push'):
    status.write_text('Loki not started: expected configured Grafana Cloud HTTPS push endpoint\n'); sys.exit(1)
if not parts.path:
    url += '/loki/api/v1/push'
user, secret = os.getenv('LOKI_USER', ''), os.getenv('LOKI_TOKEN', '')
if not user or not secret:
    status.write_text('Loki not started: missing LOKI_USER or LOKI_TOKEN\n'); sys.exit(1)
class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

opener = request.build_opener(NoRedirect)
auth = 'Basic ' + base64.b64encode(f'{user}:{secret}'.encode()).decode()
counts = collections.Counter(); processes = {}; seen_processes = set()
offset = 0; last_ts = 0; pending = []; sent = 0; captured = 0; status_code = None; disabled = False
line_re = re.compile(r'^(\d\d-\d\d\s+\d\d:\d\d:\d\d\.\d+)\s+(\d+)\s+\d+\s+([VDIWEFS])\s+([^:]+):\s*(.*)$')
name_re = r'[A-Za-z0-9._:$@/-]+'

def count(line):
    m = line_re.match(line)
    if not m:
        return
    guest_stamp, pid, level, tag, msg = m.groups(); tag = tag.strip()

    def incident(kind, proc, task_pid):
        record = dict(kind=kind, process=proc, pid=task_pid, guest_logcat_time=guest_stamp,
                      host_observed_utc=datetime.now(timezone.utc).isoformat())
        with incidents.open('a') as stream:
            print(json.dumps(record), file=stream)

    if tag == 'Watchdog' and 'WATCHDOG KILLING SYSTEM PROCESS' in msg:
        counts['framework watchdog kill report', 'system_server'] += 1
        incident('framework watchdog kill report', 'system_server', pid)
    start = re.match(r'\[\s*\d+\s*,\s*(\d+)\s*,\s*\d+\s*,\s*(' + name_re + r')\s*,', msg) if tag == 'am_proc_start' else None
    if start:
        newpid, proc = start.groups()
        if proc in seen_processes:
            counts['process start after prior start', proc] += 1
            if proc in ('zygote', 'zygote64', 'system_server'):
                incident('process start after prior start', proc, newpid)
        seen_processes.add(proc); processes[newpid] = proc
    event = re.match(r'\[\s*\d+\s*,\s*(\d+)\s*,\s*(' + name_re + r')\s*,', msg) if tag in ('am_anr', 'am_crash') else None
    if event:
        target_pid, proc = event.groups(); processes[target_pid] = proc
        kind = 'ANR' if tag == 'am_anr' else 'crash'
        counts[kind, proc] += 1
        incident(kind, proc, target_pid)
    named = re.match(r'Process: (' + name_re + r'), PID: (\d+)', msg) if tag == 'AndroidRuntime' else None
    if named:
        proc, target_pid = named.groups(); processes[target_pid] = proc
    if level in ('E', 'F'):
        counts['E/F line', processes.get(pid, f'unknown(pid={pid},tag={tag[:80]})')] += 1
    died = re.match(r'\[\s*\d+\s*,\s*(\d+)\s*,', msg) if tag == 'am_proc_died' else None
    if died:
        processes.pop(died[1], None)

def write_summary():
    text = f'captured={captured} sent={sent} queued={len(pending)}; last_push={status_code}\n'
    text += '\n'.join(f'{category}\t{process}\t{n}' for (category, process), n in sorted(counts.items())) + '\n'
    tmp = summary.with_suffix('.tmp'); tmp.write_text(text); tmp.replace(summary)

last_report = 0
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
                last_ts = max(last_ts + 1, time.time_ns())
                if not disabled:
                    pending.append((str(last_ts), line))
                captured += 1; count(line)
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
                status.write_text(f'Loki push disabled: HTTP {exc.code}; local counting continues\n')
        except (OSError, error.URLError):
            status_code = 'unreachable'
    if time.monotonic() - last_report >= 5 or stop.exists():
        write_summary(); last_report = time.monotonic()
    if stop.exists() and ((at_end and not pending) or (pending and status_code not in (200, 204))):
        status.write_text(f'Loki stopped: captured={captured} sent={sent} captured_not_sent={captured - sent} last_push={status_code}\n')
        break
    time.sleep(0.2 if pending and status_code in (200, 204) else 2)
