"""Local HTTP API used by the browser extension (127.0.0.1 only)."""
from __future__ import annotations

import json
import logging
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import APP_NAME, __version__

log = logging.getLogger("fastdm.server")

ALLOWED_ORIGIN_PREFIXES = ("chrome-extension://", "moz-extension://", "extension://", "safari-web-extension://")


class _Handler(BaseHTTPRequestHandler):
    server_version = f"{APP_NAME}/{__version__}"
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _origin_ok(self) -> bool:
        origin = self.headers.get("Origin")
        if not origin:
            return True  # local tools without an Origin header (web pages always send one)
        return origin.startswith(ALLOWED_ORIGIN_PREFIXES)

    def _send(self, code, obj):
        body = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        origin = self.headers.get("Origin")
        if origin and origin.startswith(ALLOWED_ORIGIN_PREFIXES):
            self.send_header("Access-Control-Allow-Origin", origin)
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        if not (self.headers.get("Origin") or "").startswith(ALLOWED_ORIGIN_PREFIXES):
            self._send(403, {"error": "forbidden"})
            return
        self.send_response(204)
        origin = self.headers.get("Origin") or "*"
        self.send_header("Access-Control-Allow-Origin", origin)
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        if not self._origin_ok():
            self._send(403, {"error": "forbidden"})
            return
        if self.path.startswith("/ping"):
            self._send(200, self.server.app.ping_info())
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        if not self._origin_ok():
            self._send(403, {"error": "forbidden"})
            return
        if "application/json" not in (self.headers.get("Content-Type") or ""):
            self._send(415, {"error": "json required"})
            return
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if n > 8 * 1024 * 1024:
                self._send(413, {"error": "too large"})
                return
            data = json.loads(self.rfile.read(n).decode("utf-8") or "{}")
        except Exception:
            self._send(400, {"error": "bad json"})
            return
        route = self.path.split("?")[0].rstrip("/")
        if route == "/control":
            # commands from QDMAgent (tray menu): never from a browser, and only with the agent's token
            tok = getattr(self.server.app, "agent_token", lambda: "")()
            if self.headers.get("Origin") or not tok or self.headers.get("X-QDM-Token") != tok:
                self._send(403, {"error": "forbidden"})
                return
            self.server.app.on_control(data)
            self._send(200, {"ok": True})
            return
        handler = {
            "/download": self.server.app.on_download,
            "/batch": self.server.app.on_batch,
        }.get(route)
        if not handler:
            self._send(404, {"error": "not found"})
            return
        try:
            result = handler(data) or {"ok": True}
            self._send(200, result)
        except Exception as e:
            log.exception("api error")
            self._send(500, {"error": str(e)})


class ApiServer:
    """`app` must provide ping_info(), on_download(dict), on_batch(dict).

    The on_* callbacks run on a server thread; the app is responsible for
    hopping to the GUI thread.
    """

    def __init__(self, app, port: int):
        self.app = app
        self.port = port
        self.httpd = None
        self.thread = None
        self.error = ""

    def start(self) -> bool:
        try:
            self.httpd = ThreadingHTTPServer(("127.0.0.1", self.port), _Handler)
        except OSError as e:
            self.error = str(e)
            log.error("API server could not start on port %s: %s", self.port, e)
            return False
        self.httpd.daemon_threads = True
        self.httpd.app = self.app
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True, name="api")
        self.thread.start()
        return True

    def stop(self):
        if self.httpd:
            self.httpd.shutdown()
            self.httpd.server_close()
