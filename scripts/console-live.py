#!/usr/bin/env python3
"""A live window into the guest's hvc1 root shell, for a human with a browser.

The image has no adbd, so the only control channel during the image boot is the guest's
second virtio console. console-tap.py already keeps a client attached to that socket and
forwards anything written to console-in.fifo into the guest, and QEMU logs the guest's side
to hvc-console.log. This serves both: the log as it grows, and a command box that writes
into the fifo. Every request must carry the token in the path.

usage: console-live.py <outdir> <port> <token>
"""
import http.server
import os
import socketserver
import sys
import urllib.parse

out = sys.argv[1]
port = int(sys.argv[2])
token = sys.argv[3]
log_path = os.path.join(out, "hvc-console.log")
fifo_path = os.path.join(out, "console-in.fifo")

PAGE = """<!doctype html><meta charset=utf-8><title>guest console</title>
<style>body{background:#111;color:#ddd;font:13px/1.35 monospace;margin:0}
#log{white-space:pre-wrap;padding:8px;height:80vh;overflow:auto}
#f{position:fixed;bottom:0;left:0;right:0;display:flex;padding:6px;background:#1b1b1b}
#c{flex:1;background:#000;color:#0f0;border:1px solid #333;padding:6px;font:13px monospace}
button{background:#333;color:#ddd;border:1px solid #555;padding:6px 12px;margin-left:6px}</style>
<div id=log></div><div id=f><input id=c autofocus placeholder="type a guest command, Enter sends">
<button onclick="send()">send</button></div>
<script>
let t="__TOKEN__";
async function tick(){try{let r=await fetch("/"+t+"/log");let j=await r.json();
let d=document.getElementById("log");let bottom=d.scrollTop+d.clientHeight>d.scrollHeight-40;
d.textContent=j.text;if(bottom)d.scrollTop=d.scrollHeight;}catch(e){}}
async function send(){let i=document.getElementById("c");let v=i.value;i.value="";
await fetch("/"+t+"/cmd",{method:"POST",body:v});setTimeout(tick,400);}
document.getElementById("c").addEventListener("keydown",e=>{if(e.key==="Enter")send();});
setInterval(tick,1200);tick();
</script>"""


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _ok(self, body, ctype="text/plain"):
        b = body.encode() if isinstance(body, str) else body
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        p = urllib.parse.urlparse(self.path).path
        if p == "/%s/" % token or p == "/%s" % token:
            return self._ok(PAGE.replace("__TOKEN__", token), "text/html")
        if p == "/%s/log" % token:
            try:
                with open(log_path, "rb") as f:
                    f.seek(0, 2)
                    n = f.tell()
                    f.seek(max(0, n - 40000))
                    txt = f.read().decode("utf-8", "replace")
            except Exception as e:
                txt = "no log yet: %s" % e
            import json
            return self._ok(json.dumps({"text": txt}), "application/json")
        self.send_error(404)

    def do_POST(self):
        if urllib.parse.urlparse(self.path).path != "/%s/cmd" % token:
            return self.send_error(404)
        n = int(self.headers.get("Content-Length") or 0)
        cmd = self.rfile.read(n).decode("utf-8", "replace").strip()
        if cmd:
            try:
                with open(fifo_path, "w") as f:
                    f.write(cmd + "\n")
            except Exception as e:
                return self._ok("fifo error: %s" % e)
        return self._ok("sent")


class S(socketserver.ThreadingTCPServer):
    allow_reuse_address = True


S(("127.0.0.1", port), H).serve_forever()
