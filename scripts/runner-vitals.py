#!/usr/bin/env python3
"""Record normalized host load and QEMU process/thread samples without probing the guest."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import platform
import sys
import time

out = Path(sys.argv[1])
period = 15
clock_ticks = os.sysconf('SC_CLK_TCK')

def fields(path):
    stat = path.read_text()
    end = stat.rindex(')')
    fields = stat[end + 2:].split()
    return stat[stat.index('(') + 1:end], int(fields[11]) + int(fields[12]), int(fields[19])

def rows(prefix, colon=False):
    return dict(line.split(None, 1) for line in prefix.read_text().splitlines() if ('\t' in line or ' ' in line) and (not colon or ':' in line.split(None, 1)[0]))

def sample():
    pid = int((out / 'qemu.pid').read_text())
    proc = Path(f'/proc/{pid}')
    name, ticks, lifetime = fields(proc / 'stat')
    threads = {}
    for task in (proc / 'task').iterdir():
        try:
            label, count, start = fields(task / 'stat')
            threads[(task.name, start)] = (label, count)
        except (OSError, ValueError, IndexError):
            continue
    totals = list(map(int, Path('/proc/stat').read_text().splitlines()[0].split()[1:9]))
    info = rows(proc / 'status', colon=True)
    io = rows(proc / 'io', colon=True)
    return (time.monotonic(), pid, name, lifetime, ticks, threads, sum(totals), totals[3] + totals[4], info.get('VmRSS:'), io.get('read_bytes:'), io.get('write_bytes:'))

log = out / 'runner-vitals.jsonl'
with log.open('a', buffering=1) as stream:
    print(json.dumps({'kind':'host','utc':datetime.now(timezone.utc).isoformat(),'architecture':platform.machine(), 'online_cpus':os.cpu_count(), 'runner_image_os':os.environ.get('ImageOS'), 'runner_image_version':os.environ.get('ImageVersion')}), file=stream)
    previous = None
    while True:
        try:
            current = sample()
        except (OSError, ValueError, IndexError):
            previous = None
        else:
            now,pid,name,lifetime,ticks,threads,total,idle,rss,read,write = current
            if previous and (pid,lifetime)==(previous[1],previous[3]):
                elapsed=now-previous[0]; old=previous[5]
                busy=[(count-old[key][1], key[0], label) for key,(label,count) in threads.items() if key in old]
                busy.sort(reverse=True)
                total_delta=total-previous[6]
                print(json.dumps({'kind':'sample','utc':datetime.now(timezone.utc).isoformat(),'interval_s':round(elapsed,2),'host_cpu_busy_pct':round(100*(1-(idle-previous[7])/total_delta),1) if total_delta>0 else None,'host_load_1m':Path('/proc/loadavg').read_text().split()[0],'qemu_pid':pid,'qemu_process':name,'qemu_cpu_pct_of_one_core':round((ticks-previous[4])/clock_ticks/elapsed*100,1),'qemu_rss':rss,'qemu_read_bytes_total':read,'qemu_write_bytes_total':write,'qemu_busiest_threads':[{'tid':tid,'name':label,'cpu_pct_of_one_core':round(n/clock_ticks/elapsed*100,1)} for n,tid,label in busy[:4]]}),file=stream)
            previous=current
        time.sleep(period)
