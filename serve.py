"""Loopback-only read-only dashboard. No credential or snapshot is written to disk."""
import argparse
import getpass
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit
from guard import SOL, USDC, live

PAGE = Path(__file__).with_name("demo.html").read_bytes().replace(
    b"<title>", b'<meta name="pool-guard-server" content="1"><title>', 1
)
ARGS = SimpleNamespace(mint=SOL, ref_counter=USDC, depth=100000,
                       target="58oQChx4yWmvKdwLLZzBi4ChoCc2fqCUWBkwMihLYQo2")
LOCK = threading.Lock()
CACHE = (0, 503, {"error":"Live data unavailable"})

def snapshot():
    global CACHE
    if not os.getenv("CG_PRO_KEY"):
        return 503, {"error":"Analyst access is not configured"}
    with LOCK:
        now = time.monotonic()
        if now < CACHE[0]:
            return CACHE[1:]
        try:
            status, body = 200, live(ARGS)
        except (RuntimeError, ValueError, KeyError, TypeError, OSError):
            status, body = 503, {"error":"Live data unavailable"}
        CACHE = (time.monotonic() + (45 if status == 200 else 20), status, body)
        return status, body

class Handler(BaseHTTPRequestHandler):
    def send(self, code, mimetype, body):
        self.send_response(code)
        self.send_header("Content-Type", mimetype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urlsplit(self.path).path
        if path in ("/", "/demo.html"):
            self.send(200, "text/html; charset=utf-8", PAGE)
        elif path == "/api/live":
            status, body = snapshot()
            self.send(status, "application/json", json.dumps(body).encode())
        else:
            self.send(404, "text/plain; charset=utf-8", b"Not found")

    def log_message(self, fmt, *args):
        pass

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--ask-key", action="store_true", help="read key without echo, only for this process")
    args = p.parse_args()
    if args.ask_key:
        os.environ["CG_PRO_KEY"] = getpass.getpass("CoinGecko Analyst API key: ").strip()
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        print(f"http://127.0.0.1:{args.port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
