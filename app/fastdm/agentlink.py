"""Talks to QDMAgent.exe, the tiny program that stays running when QDM is closed.

With the agent running QDM works in "agent mode":
* the agent owns the extension port (9614) and forwards to QDM on port + 1,
* the agent shows the tray icon and the notifications,
* QDM quits by itself a minute after the window is closed and nothing is downloading.

Without QDMAgent.exe (running from source, or the file is missing) QDM works
exactly as before: own tray icon, own port, stays running.
"""
from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import threading
import time
import urllib.request

from .config import DATA_DIR, IS_WINDOWS

log = logging.getLogger("fastdm.agent")

AGENT_FILE = DATA_DIR / "agent.txt"  # written by the agent: pid, port, token
STATE_FILE = DATA_DIR / "agent-state.txt"  # written by QDM for the agent
PING_FILE = DATA_DIR / "ping.json"  # what the agent answers to /ping while QDM is closed

_last_written: dict[str, str] = {}


def agent_exe() -> str | None:
    p = os.environ.get("QDM_AGENT_EXE")
    if p:
        return p if os.path.exists(p) else None
    if getattr(sys, "frozen", False):
        p = os.path.join(os.path.dirname(sys.executable), "QDMAgent.exe")
        return p if os.path.exists(p) else None
    return None


def read_agent_file() -> dict:
    try:
        out = {}
        for line in AGENT_FILE.read_text(encoding="utf-8").splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip()
        return out
    except OSError:
        return {}


def _request(path: str, body: bytes | None = None, timeout=1.5, port: int | None = None) -> bool:
    info = read_agent_file()
    token = info.get("token")
    if not token:
        return False
    port = port or int(info.get("port") or 9614)
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=body,
                                 headers={"X-QDM-Token": token, "Content-Type": "text/plain; charset=utf-8"},
                                 method="POST" if body is not None else "GET")
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # never through a proxy
        with opener.open(req, timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False


def is_alive() -> bool:
    return _request("/agent/status")


def start() -> bool:
    """Start the agent (if it exists) and wait until it answers."""
    exe = agent_exe()
    if not exe:
        return False
    try:
        flags = 0x00000008 | 0x00000200 if IS_WINDOWS else 0  # DETACHED_PROCESS | NEW_PROCESS_GROUP
        subprocess.Popen([exe], creationflags=flags, close_fds=True, cwd=os.path.dirname(exe),
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        log.exception("could not start the agent")
        return False
    for _ in range(30):
        time.sleep(0.1)
        if is_alive():
            return True
    return False


def notify(title: str, text: str):
    body = f"{title}\n{text}".encode("utf-8")
    threading.Thread(target=_request, args=("/agent/notify", body, 3), daemon=True).start()


def exit_agent():
    _request("/agent/exit", b"", timeout=2)


def token() -> str:
    return read_agent_file().get("token", "")


def _write_if_changed(path, text: str):
    key = str(path)
    if _last_written.get(key) == text:
        return
    tmp = str(path) + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        os.replace(tmp, path)
        _last_written[key] = text
    except OSError:
        log.exception("could not write %s", path)


def write_state(port: int, clipboard: bool, exts: list, next_wake: int, labels: dict, ping: dict):
    lines = [
        f"port={int(port)}",
        f"clipboard={1 if clipboard else 0}",
        "exts=" + ",".join(e.lower().strip(".") for e in (exts or []) if e),
        f"next_wake={int(next_wake or 0)}",
    ]
    for k, v in labels.items():
        lines.append(f"{k}={v.replace(chr(10), ' ')}")
    _write_if_changed(STATE_FILE, "\n".join(lines) + "\n")
    _write_if_changed(PING_FILE, json.dumps({**ping, "agent": True}))
