"""Local probe for the desktop protocol. Run only in tmp/native/app."""
from __future__ import annotations

import json
import os
from pathlib import Path
import secrets
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading
import time

app = Path.cwd()
assert app == Path(__file__).resolve().parents[1]
assert os.environ["PYTHONUTF8"] == "1" and os.environ["PYTHONIOENCODING"] == "utf-8"
mode = (app / "case.txt").read_text("utf-8").strip()
token = secrets.token_urlsafe(32)
requests = []
body = """<!doctype html><meta charset=utf-8><title>Native protocol probe</title>
<link rel=icon href="data:,"><style>
body{background:#121416;color:white;font:20px 'Segoe UI';margin:0}
h1{app-region:drag;margin:24px;border-left:6px solid coral;padding:0 12px}
pre{margin:24px}</style><h1>Native protocol test</h1><pre>Ready</pre>
<script>
const bridge = chrome.webview;
window.events = [];
bridge.addEventListener('message',e => window.events.push(e.data));
bridge.postMessage({action:'state'});
addEventListener('resize',()=>{
  document.querySelector('pre').textContent = [innerWidth,innerHeight,devicePixelRatio].join(' / ');
});
</script>
""".encode()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        allowed = self.path.startswith('/' + token + '/')
        requests.append('inside' if allowed else 'outside')
        self.send_response(500 if mode == "http-error" else 200)
        self.send_header("Content-Type", "text/html;charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True)
    thread.start()
    if mode == "early-exit":
        print("资源服务未就绪", file=sys.stderr)
        sys.exit(11)
    if mode == "bad":
        print(f"http://127.0.0.1:{port}/bad/", flush=True)
    elif mode == "stderr":
        print(f"http://127.0.0.1:{port}/", flush=True)
        print(f"诊断 http://127.0.0.1:{port}/{'s' * 37}/", file=sys.stderr)
    elif mode != "timeout":
        print(f"http://127.0.0.1:{port}/{token}/", flush=True)
    if mode == "noise":
        for i in range(500):
            print("stdout " + ("x" * 1000))
            print("stderr " + ("y" * 1000), file=sys.stderr)
    (app / "ready.json").write_text(json.dumps({"pid": os.getpid(), "mode": mode}), encoding="utf-8")
    assert sys.stdin.buffer.read() == b""
    time.sleep(0.3)
    server.shutdown()
    (app / "closed.json").write_text(json.dumps({"pid": os.getpid(), "mode": mode, "requests": requests}), encoding="utf-8")
