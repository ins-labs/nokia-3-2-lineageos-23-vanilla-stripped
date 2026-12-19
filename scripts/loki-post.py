#!/usr/bin/env python3
"""Push a chunk of lines to Grafana Cloud Loki as individual log entries.

Called once a second by live-post.sh. One entry per line, so the query shows the guest
console as it happened. Labels: job, run_id, variant, source, stage. A push that fails or
times out is dropped: logging must never stall or fail a boot.
"""
import json, os, sys, time, urllib.request, base64

def main():
    path, run_id, variant, source, stage = sys.argv[1:6]
    url = os.environ.get("LOKI_URL", "")
    user = os.environ.get("LOKI_USER", "")
    token = os.environ.get("LOKI_TOKEN", "")
    if not (url and user and token):
        return 0
    try:
        with open(path, "r", errors="replace") as fh:
            lines = [l.rstrip("\n") for l in fh if l.strip()]
    except OSError:
        return 0
    if not lines:
        return 0
    ts = str(int(time.time() * 1e9))
    values = [[ts, line[:4000]] for line in lines[-400:]]
    body = json.dumps({"streams": [{"stream": {"job": "rom-harness", "run_id": run_id,
                                              "variant": variant, "source": source,
                                              "stage": stage},
                                    "values": values}]}).encode()
    auth = base64.b64encode(("%s:%s" % (user, token)).encode()).decode()
    req = urllib.request.Request(url, data=body, method="POST",
                                 headers={"Content-Type": "application/json",
                                          "Authorization": "Basic " + auth})
    try:
        urllib.request.urlopen(req, timeout=1).read()
    except Exception:
        pass
    return 0

if __name__ == "__main__":
    sys.exit(main())
