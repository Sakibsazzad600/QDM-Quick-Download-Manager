"""Tiny HTTP server with Range support, throttling and fault injection for tests."""
import os
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DATA = {}  # path -> bytes


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    throttle = 0  # bytes per second per connection, 0 = unlimited
    fail_every = 0  # drop connection after N bytes (0 = never)
    no_range = set()

    def log_message(self, *a):
        pass

    def do_GET(self):
        path = self.path.split("?")[0]
        if path not in DATA:
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        body = DATA[path]
        size = len(body)
        rng = self.headers.get("Range")
        start, end = 0, size - 1
        partial = False
        if rng and path not in self.no_range:
            m = re.match(r"bytes=(\d+)-(\d*)", rng)
            if m:
                start = int(m.group(1))
                end = int(m.group(2)) if m.group(2) else size - 1
                end = min(end, size - 1)
                partial = True
                if start >= size:
                    self.send_response(416)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
        self.send_response(206 if partial else 200)
        ctype = "text/html; charset=utf-8" if path.endswith(".html") else (
            "video/mp4" if path.endswith(".mp4") else "application/octet-stream")
        self.send_header("Content-Type", ctype)
        if path.endswith("cd"):
            self.send_header("Content-Disposition", "attachment; filename*=UTF-8''%E0%A6%AC%E0%A6%BE%E0%A6%82%E0%A6%B2%E0%A6%BE%20file.zip")
        if partial:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        self.end_headers()
        pos = start
        sent = 0
        try:
            while pos <= end:
                n = min(16384, end - pos + 1)
                self.wfile.write(body[pos : pos + n])
                pos += n
                sent += n
                if self.fail_every and sent >= self.fail_every:
                    self.close_connection = True
                    return
                if self.throttle:
                    time.sleep(n / self.throttle)
        except (BrokenPipeError, ConnectionResetError):
            pass


def serve(port=0):
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    srv.daemon_threads = True
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv


def add_file(path, size):
    DATA[path] = os.urandom(size)
    return DATA[path]
