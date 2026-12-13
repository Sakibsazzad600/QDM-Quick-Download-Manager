"""Protect saved passwords with Windows DPAPI (tied to the Windows user)."""
from __future__ import annotations

import base64

from .config import IS_WINDOWS

PREFIX = "dpapi:"


def protect(text: str) -> str:
    if not text or text.startswith(PREFIX) or not IS_WINDOWS:
        return text or ""
    try:
        import ctypes
        from ctypes import wintypes

        class BLOB(ctypes.Structure):
            _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

        data = text.encode("utf-8")
        inp = BLOB(len(data), ctypes.cast(ctypes.create_string_buffer(data, len(data)), ctypes.POINTER(ctypes.c_char)))
        out = BLOB()
        if not ctypes.windll.crypt32.CryptProtectData(ctypes.byref(inp), None, None, None, None, 0, ctypes.byref(out)):
            return text
        raw = ctypes.string_at(out.pbData, out.cbData)
        ctypes.windll.kernel32.LocalFree(out.pbData)
        return PREFIX + base64.b64encode(raw).decode()
    except Exception:
        return text


def unprotect(text: str) -> str:
    if not text or not text.startswith(PREFIX):
        return text or ""
    if not IS_WINDOWS:
        return ""
    try:
        import ctypes
        from ctypes import wintypes

        class BLOB(ctypes.Structure):
            _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

        raw = base64.b64decode(text[len(PREFIX):])
        inp = BLOB(len(raw), ctypes.cast(ctypes.create_string_buffer(raw, len(raw)), ctypes.POINTER(ctypes.c_char)))
        out = BLOB()
        if not ctypes.windll.crypt32.CryptUnprotectData(ctypes.byref(inp), None, None, None, None, 0, ctypes.byref(out)):
            return ""
        val = ctypes.string_at(out.pbData, out.cbData).decode("utf-8")
        ctypes.windll.kernel32.LocalFree(out.pbData)
        return val
    except Exception:
        return ""
