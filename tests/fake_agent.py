"""A Python stand-in for agent/qdm_agent.c with the same HTTP protocol, for tests on Linux.

Usage: fake_agent.py DATA_DIR QDM_CMD...   (QDM_CMD is how to start QDM, e.g. python app/main.py)
Prints NOTIFY <title> | <text> for every notification it receives.
"""
import os
import secrets
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DATA = sys.argv[1]
QDM_CMD = sys.argv[2:]
TOKEN = secrets.token_hex(16)
PORT = 9614
lock = threading.Lock()
launch_until = 0.0
EXT = ("chrome-extension://", "moz-extension://")


def qdm_running():
    try:
        with socket.create_connection(("127.0.0.1", PORT + 1), 0.3):
            return True
    except OSError:
        return False


def launch(*args):
    subprocess.Popen(QDM_CMD + list(args), start_new_session=True)


def ensure_qdm():
    global launch_until
    if qdm_running():
        return True
    with lock:
        if time.time() > launch_until:
            launch_until = time.time() + 30
            launch("--minimized", "--from-agent")
    for _ in range(150):
        time.sleep(0.2)
        if qdm_running():
            return True
    return False


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _reply(self, code, body: bytes, ctype="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        o = self.headers.get("Origin") or ""
        if o.startswith(EXT):
            self.send_header("Access-Control-Allow-Origin", o)
        self.end_headers()
        self.wfile.write(body)
        self.close_connection = True

    def _proxy(self, body):
        s = socket.create_connection(("127.0.0.1", PORT + 1), 15)
        head = f"{self.command} {self.path} HTTP/1.1\r\nHost: 127.0.0.1\r\n"
        if self.headers.get("Origin"):
            head += f"Origin: {self.headers['Origin']}\r\n"
        if self.headers.get("Content-Type"):
            head += f"Content-Type: {self.headers['Content-Type']}\r\n"
        head += f"Content-Length: {len(body)}\r\nConnection: close\r\n\r\n"
        s.sendall(head.encode() + body)
        data = b""
        while True:
            k = s.recv(8192)
            if not k:
                break
            data += k
        s.close()
        self.wfile.write(data)
        self.close_connection = True

    def _handle(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n) if n else b""
        route = self.path.split("?")[0].rstrip("/")
        origin = self.headers.get("Origin") or ""
        if route.startswith("/agent/"):
            if origin or self.headers.get("X-QDM-Token") != TOKEN:
                return self._reply(403, b'{"error":"forbidden"}')
            if route == "/agent/status":
                return self._reply(200, b'{"ok":true,"agent":true}')
            if route == "/agent/notify":
                t = body.decode("utf-8").split("\n", 1)
                print("NOTIFY", t[0], "|", t[1] if len(t) > 1 else "", flush=True)
                return self._reply(200, b'{"ok":true}')
            if route == "/agent/exit":
                self._reply(200, b'{"ok":true}')
                print("EXIT", flush=True)
                threading.Thread(target=lambda: (time.sleep(0.2), os._exit(0))).start()
                return None
            return self._reply(404, b"{}")
        if origin and not origin.startswith(EXT):
            return self._reply(403, b'{"error":"forbidden"}')
        if route == "/ping":
            if qdm_running():
                return self._proxy(body)
            try:
                return self._reply(200, open(os.path.join(DATA, "ping.json"), "rb").read())
            except OSError:
                return self._reply(200, b'{"ok":true,"agent":true}')
        if self.command == "POST" and route in ("/download", "/batch"):
            if ensure_qdm():
                return self._proxy(body)
            return self._reply(503, b'{"ok":false}')
        return self._reply(404, b"{}")

    do_GET = do_POST = _handle


with open(os.path.join(DATA, "agent.txt"), "w") as f:
    f.write(f"pid={os.getpid()}\nport={PORT}\ntoken={TOKEN}\n")
srv = ThreadingHTTPServer(("127.0.0.1", PORT), H)
print("AGENT READY", flush=True)
srv.serve_forever()
