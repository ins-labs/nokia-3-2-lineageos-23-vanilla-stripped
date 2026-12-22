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
import subprocess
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
# B15: "Loki push every line, scoped token vault-only; push failure 3x = halt". Every attempt is
# recorded so a lane can be read back, and three consecutive failures stop the pass instead of
# letting it run on with no log. Before this the shipper retried forever and a 401 disabled the
# push silently: the run finished with a gap and nothing said so.
pushes = out / 'loki-push.log'
halt_file = out / 'live-state' / 'loki-halt'
consecutive_failures = 0
HALT_AFTER = 3


def capture_loki(line):
    """§15.1 source 8 (loki): the push result, into the capture file the forwarder tails.

    A no-op unless the lane turned the log agent on (LOGAGENT_CAPTURES unset), so a lane
    that did not opt in writes exactly what it wrote before.  It goes through
    scripts/logagent-capture.sh so the readiness record has one implementation.
    """
    directory = os.environ.get('LOGAGENT_CAPTURES')
    if not directory:
        return
    helper = Path(__file__).resolve().parent / 'logagent-capture.sh'
    if not helper.is_file():
        return
    try:
        subprocess.run([str(helper), 'loki', line], check=False, timeout=5,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        pass


def record_push(result, batch_lines):
    stamp = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    line = ('{} source=guest-logcat result={} batch={} captured={} sent={} pending={} '
            'consecutive_failures={} last_push={}'.format(
                stamp, result, batch_lines, captured, sent, len(pending),
                consecutive_failures, status_code))
    with pushes.open('a') as stream:
        stream.write(line + '\n')
    capture_loki(line)


def halt(reason):
    stamp = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    halt_file.parent.mkdir(parents=True, exist_ok=True)
    halt_file.write_text('{} loki push halted after {} consecutive failures: {}; captured={} sent={} unsent={}\n'.format(
        stamp, consecutive_failures, reason, captured, sent, captured - sent))
    with pushes.open('a') as stream:
        stream.write('{} source=guest-logcat result=halt batch=0 captured={} sent={} pending={} '
                     'consecutive_failures={} last_push={} reason={}\n'.format(
                         stamp, captured, sent, len(pending), consecutive_failures, status_code, reason))
    status.write_text('LOKI-PUSH-HALT: {} consecutive push failures ({}); captured={} sent={} unsent={}; '
                      'the pass is halted because its log has a hole\n'.format(
                          consecutive_failures, reason, captured, sent, captured - sent))
line_re = re.compile(r'^(\d\d-\d\d\s+\d\d:\d\d:\d\d\.\d+)\s+(\d+)\s+(\d+)\s+([VDIWEFS])\s+([^:]+):\s*(.*)$')
name_re = r'[A-Za-z0-9._:$@/-]+'

# B14: every incident also gets an event record the alert check can join on. The stamp that
# matters is host_mono, taken here, by the host-side reader, at the moment it saw the line - the
# guest's logcat stamp stays in the record as context and is never the thing subtracted, because
# the two clocks run at different rates (B9).
events_file = out / 'alert-events.jsonl'
event_seq = 0


def emit_event(source, proc, task_pid, guest_stamp):
    global event_seq
    event_seq += 1
    record = dict(event_id='{}-{:06d}'.format(run, event_seq), source=source, host_mono=time.monotonic(),
                  host_utc=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), process=proc,
                  pid=task_pid, run=run, guest_logcat_time=guest_stamp)
    try:
        with events_file.open('a') as stream:
            print(json.dumps(record), file=stream)
    except OSError:
        pass


def incident(kind, proc, task_pid, stamp, source=None):
    record = dict(kind=kind, process=proc, pid=task_pid, guest_logcat_time=stamp, run_id=run)
    with incidents.open('a') as stream:
        print(json.dumps(record), file=stream)
    if source:
        emit_event(source, proc, task_pid, stamp)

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
                incident('process start after prior start', proc, newpid, stamp, source='pid-churn')
        seen_processes.add(proc); processes[newpid] = proc
    event = re.match(r'\[\s*\d+\s*,\s*(\d+)\s*,\s*(' + name_re + r')\s*,', msg) if tag in ('am_anr', 'am_crash') else None
    if event:
        target_pid, proc = event.groups(); processes[target_pid] = proc
        kind = 'ANR' if tag == 'am_anr' else 'crash'
        counts[kind, proc] += 1
        incident(kind, proc, target_pid, stamp, source='anr' if tag == 'am_anr' else 'panic')
    named = re.match(r'Process: (' + name_re + r'), PID: (\d+)', msg) if tag == 'AndroidRuntime' else None
    if named:
        proc, target_pid = named.groups(); processes[target_pid] = proc
    if tag == 'Watchdog' and 'WATCHDOG KILLING SYSTEM PROCESS' in msg:
        counts['framework watchdog kill report', 'system_server'] += 1
        incident('framework watchdog kill report', 'system_server', pid, stamp, source='panic')
    if level in ('E', 'F'):
        counts['E/F line', processes.get(pid, f'unknown(pid={pid},tag={tag[:80]})')] += 1
    # OOM: the kill lines. am_kill names the process and the reason; lowmemorykiller prints the
    # same decision from the kernel side. Either one is an OOM event the lane has to react to.
    if tag == 'am_kill' and 'oom' in msg.lower():
        counts['OOM kill', msg.split(',')[0][:80]] += 1
        incident('am_kill oom', msg.split(',')[0].strip() or 'unknown', pid, stamp, source='oom')
    if tag in ('lowmemorykiller', 'lmkd') and ('kill' in msg.lower() or 'died' in msg.lower()):
        counts['OOM kill', tag] += 1
        incident('lowmemorykiller kill', msg.split(',')[0][:80], pid, stamp, source='oom')
    # Tombstone: the guest's own poller already reports what it looked at and found.
    look = re.match(r'.*looked_at=(\S+)\s+found=(\d+)', msg) if tag.startswith('TOMBSTONE-LOOK') or 'TOMBSTONE-LOOK' in line else None
    if look:
        counts['tombstone look', look.group(1)] += 1
        if int(look.group(2)) > 0:
            incident('tombstone found', look.group(1), pid, stamp, source='tombstone')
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
boot_banners = 0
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
                    # Reset: the guest booting a second time. The console carries the kernel's own
                    # banner, so a second one is a reboot rather than a slow boot - the reader sees
                    # it here, on the host, and stamps it with the host clock like every other event.
                    if b'Booting Linux' in raw:
                        boot_banners += 1
                        if boot_banners >= 2:
                            emit_event('reset', 'kernel', 0, '')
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
                consecutive_failures = 0
                record_push('ok', len(batch))
            except error.HTTPError as exc:
                status_code = exc.code
                consecutive_failures += 1
                record_push('fail', len(batch))
                if exc.code in (301, 302, 303, 307, 308, 400, 401, 403, 404, 413):
                    disabled = True
                    pending.clear()
                    push_off = f'HTTP {exc.code}'
                    status.write_text(f'Loki push disabled: HTTP {exc.code}; local capture continues in guest-logcat.txt\n')
            except (OSError, error.URLError):
                status_code = 'unreachable'
                consecutive_failures += 1
                record_push('fail', len(batch))
            if consecutive_failures >= HALT_AFTER:
                halt(status_code)
                break
        if time.monotonic() - last_report >= 5 or stop.exists():
            write_summary(); last_report = time.monotonic()
        if stop.exists() and ((at_end and not pending) or (pending and status_code not in (200, 204))):
            break
        time.sleep(0.2 if pending and status_code in (200, 204) else 2)
if halt_file.exists():
    pass
elif push_off:
    status.write_text(f'Loki push off: {push_off}; captured={captured} lines in guest-logcat.txt\n')
else:
    status.write_text(f'Loki stopped: captured={captured} sent={sent} captured_not_sent={captured - sent} last_push={status_code}\n')
