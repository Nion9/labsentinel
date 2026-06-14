"""HTTP layer.

Deliberately built on the standard library (http.server) so the dashboard
has zero runtime dependencies and starts anywhere Python does. A background
thread drives the monitor poll loop; request handlers only read cached
snapshots or trigger remediation.

Endpoints
  GET  /                      dashboard (static)
  GET  /api/status            current fleet snapshot
  GET  /api/alerts            active alerts
  GET  /api/alerts/log        recent alert history (from SQLite)
  GET  /api/history?host=ID   metric history for sparklines
  POST /api/remediate         body: {"host": "...", "action": "..."}
  GET  /api/health            liveness probe
"""
from __future__ import annotations

import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

WEB_DIR = os.path.join(os.path.dirname(__file__), "web")
_MIME = {".html": "text/html", ".css": "text/css", ".js": "application/javascript",
         ".svg": "image/svg+xml", ".ico": "image/x-icon"}


class Poller(threading.Thread):
    """Drives monitor.poll() on a fixed interval until stopped."""

    def __init__(self, monitor, interval: int):
        super().__init__(daemon=True)
        self.monitor = monitor
        self.interval = max(1, int(interval))
        self._stop = threading.Event()
        self._ticks = 0

    def run(self) -> None:
        while not self._stop.is_set():
            try:
                self.monitor.poll()
                self._ticks += 1
                if self._ticks % 100 == 0:
                    self.monitor.store.prune()
            except Exception as exc:  # keep the loop alive
                print(f"[poller] error: {exc}")
            self._stop.wait(self.interval)

    def stop(self) -> None:
        self._stop.set()


def make_handler(monitor):
    class Handler(BaseHTTPRequestHandler):
        server_version = "LabSentinel"

        def log_message(self, fmt, *args):  # quieter logs
            return

        def _send_json(self, obj, code: int = 200):
            body = json.dumps(obj).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _send_static(self, rel: str):
            rel = rel.lstrip("/") or "index.html"
            full = os.path.normpath(os.path.join(WEB_DIR, rel))
            if not full.startswith(WEB_DIR) or not os.path.isfile(full):
                self.send_error(404, "not found")
                return
            ext = os.path.splitext(full)[1]
            with open(full, "rb") as fh:
                body = fh.read()
            self.send_response(200)
            self.send_header("Content-Type", _MIME.get(ext, "application/octet-stream"))
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            parsed = urlparse(self.path)
            path = parsed.path
            if path == "/api/status":
                return self._send_json(monitor.snapshot())
            if path == "/api/alerts":
                return self._send_json(monitor.active_alerts())
            if path == "/api/alerts/log":
                return self._send_json(monitor.store.recent_alerts())
            if path == "/api/history":
                host = parse_qs(parsed.query).get("host", [""])[0]
                if not host:
                    return self._send_json({"error": "host query param required"}, 400)
                return self._send_json(monitor.store.history(host))
            if path == "/api/health":
                return self._send_json({"ok": True, "ts": time.time()})
            if path in ("/", "/index.html"):
                return self._send_static("index.html")
            return self._send_static(path)

        def do_POST(self):
            if urlparse(self.path).path != "/api/remediate":
                return self.send_error(404, "not found")
            length = int(self.headers.get("Content-Length", 0))
            try:
                payload = json.loads(self.rfile.read(length) or b"{}")
                host = payload["host"]
                action = payload["action"]
            except (ValueError, KeyError):
                return self._send_json({"error": "expected JSON {host, action}"}, 400)
            result = monitor.remediate(host, action)
            return self._send_json({"result": result})

    return Handler


def serve(monitor, host: str = "0.0.0.0", port: int = 8089, interval: int = 5):
    poller = Poller(monitor, interval)
    monitor.poll()          # one synchronous poll so the page isn't empty
    poller.start()
    httpd = ThreadingHTTPServer((host, port), make_handler(monitor))
    # 0.0.0.0 is a bind address, not something a browser can visit — show a
    # URL the user can actually click.
    display_host = "localhost" if host in ("0.0.0.0", "") else host
    print(f"LabSentinel dashboard -> http://{display_host}:{port}  "
          f"(listening on {host}:{port}, poll every {interval}s)")
    print("   press Ctrl+C to stop")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nshutting down...")
    finally:
        poller.stop()
        httpd.server_close()
        monitor.store.close()
