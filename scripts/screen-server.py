#!/usr/bin/env python3
"""A browser screen for any adb device, with input.

Serves a page that shows the device's framebuffer (adb exec-out screencap) and sends taps,
swipes and keys back through adb, so a human can open the URL and drive the device, and the
same page is what the automated probes screenshot. Standard library only: no websocket, no
extra package, works the same on the emulator, on Cuttlefish and on a QEMU guest.

usage: screen-server.py <port> [adb-serial]
"""
import http.server
import io
import json
import os
import socketserver
import subprocess
import sys
import threading
import urllib.parse

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8099
SERIAL = sys.argv[2] if len(sys.argv) > 2 else ""
LOG = []


def adb(*args, timeout=20):
    cmd = ["adb"] + (["-s", SERIAL] if SERIAL else []) + list(args)
    try:
        out = subprocess.run(cmd, capture_output=True, timeout=timeout)
        return out.returncode, out.stdout, out.stderr.decode("utf-8", "replace").strip()
    except subprocess.TimeoutExpired:
        return 124, b"", "timeout"


PAGE = """<!doctype html><meta charset=utf-8>
<title>Instinct ROM harness screen</title>
<style>
 body{background:#111;color:#ddd;font:14px system-ui;margin:0;padding:12px}
 #wrap{display:inline-block;position:relative}
 img{display:block;max-width:92vw;max-height:78vh;border:1px solid #333;image-rendering:auto;cursor:crosshair}
 #bar{margin:10px 0;display:flex;gap:8px;flex-wrap:wrap;align-items:center}
 button,input{background:#222;color:#ddd;border:1px solid #444;border-radius:4px;padding:5px 9px;font:inherit}
 button:hover{background:#2c2c2c}
 #status{color:#8a8;margin-left:8px}
 code{color:#9cf}
</style>
<div id=bar>
 <button onclick="key('KEYCODE_HOME')">Home</button>
 <button onclick="key('KEYCODE_BACK')">Back</button>
 <button onclick="key('KEYCODE_APP_SWITCH')">Recents</button>
 <button onclick="key('KEYCODE_WAKEUP')">Wake</button>
 <button onclick="key('KEYCODE_POWER')">Power</button>
 <button onclick="swipe('up')">Swipe up</button>
 <button onclick="swipe('down')">Swipe down</button>
 <input id=txt placeholder="text to type" size=18>
 <button onclick="typetext()">Type</button>
 <span id=status></span>
</div>
<div id=wrap><img id=scr alt="device screen"></div>
<p>Click the screen to tap, drag across it to swipe. <code id=dev></code></p>
<script>
const img=document.getElementById('scr'), st=document.getElementById('status');
let down=null;
function note(t){st.textContent=t;}
function frame(){img.src='/frame?t='+Date.now();}
img.onerror=()=>{note('no frame');};
setInterval(frame,1000);frame();
async function post(path,body){
  const r=await fetch(path,{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify(body||{})});
  note(r.ok?'ok':'error '+r.status); frame();
}
function coords(ev){
  const r=img.getBoundingClientRect();
  return [Math.round((ev.clientX-r.left)*img.naturalWidth/r.width),
          Math.round((ev.clientY-r.top)*img.naturalHeight/r.height)];
}
img.addEventListener('pointerdown',e=>{down=coords(e);});
img.addEventListener('pointerup',async e=>{
  const up=coords(e);
  if(down && (Math.abs(up[0]-down[0])>20||Math.abs(up[1]-down[1])>20)){ await post('/swipe',{x1:down[0],y1:down[1],x2:up[0],y2:up[1]}); }
  else { await post('/tap',{x:up[0],y:up[1]}); }
  down=null;
});
function key(k){post('/key',{key:k});}
function typetext(){post('/type',{text:document.getElementById('txt').value});}
function swipe(dir){
  const w=img.naturalWidth||1080,h=img.naturalHeight||1920;
  if(dir==='up')post('/swipe',{x1:w/2,y1:h*0.75,x2:w/2,y2:h*0.25});
  else post('/swipe',{x1:w/2,y1:h*0.25,x2:w/2,y2:h*0.75});
}
fetch('/device').then(r=>r.text()).then(t=>{document.getElementById('dev').textContent=t;});
</script>"""


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        LOG.append("%s %s" % (self.address_string(), fmt % args))

    def _send(self, code, body, ctype="text/plain; charset=utf-8"):
        if isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("content-type", ctype)
        self.send_header("content-length", str(len(body)))
        self.send_header("cache-control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        if path in ("/", "/index.html"):
            return self._send(200, PAGE, "text/html; charset=utf-8")
        if path == "/device":
            rc, out, err = adb("get-state")
            rel = adb("shell", "getprop", "ro.build.version.release")[1].decode(errors="replace").strip()
            bc = adb("shell", "getprop", "sys.boot_completed")[1].decode(errors="replace").strip()
            return self._send(200, "adb=%s android=%s boot_completed=%s" % (out.decode(errors="replace").strip() or err, rel, bc))
        if path == "/frame":
            rc, out, err = adb("exec-out", "screencap", "-p", timeout=25)
            if rc == 0 and out[:8] == b"\x89PNG\r\n\x1a\n":
                return self._send(200, out, "image/png")
            return self._send(503, "no frame: %s" % err)
        if path == "/logcat":
            rc, out, err = adb("logcat", "-d", "-t", "200", timeout=25)
            return self._send(200, out.decode(errors="replace"))
        return self._send(404, "not found")

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        length = int(self.headers.get("content-length") or 0)
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except Exception:
            body = {}
        if path == "/tap":
            rc, out, err = adb("shell", "input", "tap", str(int(body.get("x", 0))), str(int(body.get("y", 0))))
        elif path == "/swipe":
            rc, out, err = adb("shell", "input", "swipe", str(int(body.get("x1", 0))), str(int(body.get("y1", 0))),
                               str(int(body.get("x2", 0))), str(int(body.get("y2", 0))), "300")
        elif path == "/key":
            rc, out, err = adb("shell", "input", "keyevent", str(body.get("key", "KEYCODE_HOME")))
        elif path == "/type":
            text = str(body.get("text", "")).replace(" ", "%s")
            rc, out, err = adb("shell", "input", "text", text)
        else:
            return self._send(404, "not found")
        return self._send(200 if rc == 0 else 500, "ok" if rc == 0 else err)


class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


if __name__ == "__main__":
    Server(("0.0.0.0", PORT), Handler).serve_forever()
