"""Lets the browser extension start QDM when it is not running.

The extension calls ``runtime.sendNativeMessage``. Chrome/Edge/Brave/Firefox then
run QDM.exe with the extension origin as an argument (see ``is_host_launch``);
that short-lived process starts the real app in the background and exits.

Registration is per-user (HKCU) and is refreshed every time QDM starts, so it
also follows the portable version if it is moved.
"""
from __future__ import annotations

import json
import logging
import os
import struct
import subprocess
import sys

from . import CHROME_EXTENSION_ID, FIREFOX_EXTENSION_ID, NATIVE_HOST_NAME
from .config import DATA_DIR, IS_WINDOWS

log = logging.getLogger("fastdm.nativehost")

HOST_DIR = DATA_DIR / "native-host"

_CHROMIUM_KEYS = [
    r"Software\Google\Chrome\NativeMessagingHosts",
    r"Software\Microsoft\Edge\NativeMessagingHosts",
    r"Software\BraveSoftware\Brave-Browser\NativeMessagingHosts",
    r"Software\Chromium\NativeMessagingHosts",
    r"Software\Vivaldi\NativeMessagingHosts",
]
_FIREFOX_KEYS = [r"Software\Mozilla\NativeMessagingHosts"]


def _exe() -> str | None:
    if getattr(sys, "frozen", False):
        return sys.executable
    return None  # running from source: nothing sensible to register


def manifests(exe: str) -> dict:
    common = {
        "name": NATIVE_HOST_NAME,
        "description": "Starts QDM for the QDM browser extension",
        "path": exe,
        "type": "stdio",
    }
    return {
        "chromium": {**common, "allowed_origins": [f"chrome-extension://{CHROME_EXTENSION_ID}/"]},
        "firefox": {**common, "allowed_extensions": [FIREFOX_EXTENSION_ID]},
    }


def register():
    if not IS_WINDOWS:
        return
    exe = _exe()
    if not exe:
        return
    try:
        import winreg

        HOST_DIR.mkdir(parents=True, exist_ok=True)
        paths = {}
        for kind, data in manifests(exe).items():
            p = HOST_DIR / f"{kind}.json"
            p.write_text(json.dumps(data, indent=2), encoding="utf-8")
            paths[kind] = str(p)
        for kind, keys in (("chromium", _CHROMIUM_KEYS), ("firefox", _FIREFOX_KEYS)):
            for base in keys:
                k = winreg.CreateKey(winreg.HKEY_CURRENT_USER, base + "\\" + NATIVE_HOST_NAME)
                winreg.SetValueEx(k, "", 0, winreg.REG_SZ, paths[kind])
                winreg.CloseKey(k)
    except Exception:
        log.exception("native host registration failed")


def is_host_launch(args: list[str]) -> bool:
    """True when a browser started us as its native messaging host."""
    for a in args:
        if a.startswith(("chrome-extension://", "moz-extension://")) or a == FIREFOX_EXTENSION_ID:
            return True
        if a.lower().endswith(os.sep + "firefox.json") or a.lower().endswith("/firefox.json"):
            return True
    return False


def _reply(obj):
    """Write one native-messaging reply. Best effort: a windowed exe may have no stdout."""
    data = json.dumps(obj).encode("utf-8")
    try:
        out = sys.stdout.buffer if sys.stdout else os.fdopen(1, "wb", closefd=False)
        out.write(struct.pack("<I", len(data)) + data)
        out.flush()
    except Exception:
        pass


def run_host() -> int:
    """Start the real app (detached, in the tray) and answer the browser."""
    exe = sys.executable
    frozen = getattr(sys, "frozen", False)
    agent = os.path.join(os.path.dirname(exe), "QDMAgent.exe") if frozen else ""
    if agent and os.path.exists(agent):
        args = [agent]  # the agent answers the extension and starts QDM itself when a download arrives
    elif frozen:
        args = [exe, "--minimized", "--from-browser"]
    else:
        args = [exe, os.path.abspath(sys.argv[0]), "--minimized", "--from-browser"]
    started = False
    if IS_WINDOWS:
        DETACHED = 0x00000008
        NEW_GROUP = 0x00000200
        BREAKAWAY = 0x01000000
        for flags in (DETACHED | NEW_GROUP | BREAKAWAY, DETACHED | NEW_GROUP):
            try:
                subprocess.Popen(args, creationflags=flags, close_fds=True,
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                started = True
                break
            except OSError:
                continue
    else:
        try:
            subprocess.Popen(args, start_new_session=True, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            started = True
        except OSError:
            pass
    _reply({"ok": started})
    return 0
