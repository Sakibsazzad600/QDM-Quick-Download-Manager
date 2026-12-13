"""Networking and filename helpers."""
from __future__ import annotations

import mimetypes
import os
import re
import threading
import time
from urllib.parse import unquote, urlparse

import requests

DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)

_INVALID = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}

mimetypes.add_type("video/mp4", ".mp4")
mimetypes.add_type("video/webm", ".webm")
mimetypes.add_type("audio/mpeg", ".mp3")
mimetypes.add_type("application/x-7z-compressed", ".7z")
mimetypes.add_type("application/vnd.rar", ".rar")
mimetypes.add_type("application/vnd.android.package-archive", ".apk")


def sanitize_filename(name: str, fallback: str = "download") -> str:
    name = _INVALID.sub("_", name or "").strip().strip(".").strip()
    name = re.sub(r"\s+", " ", name)
    if not name:
        name = fallback
    stem, dot, ext = name.rpartition(".")
    if (stem if dot else name).upper() in _RESERVED:
        name = "_" + name
    if len(name) > 180:
        if dot and len(ext) <= 10:
            name = stem[: 180 - len(ext) - 1] + "." + ext
        else:
            name = name[:180]
    return name


def filename_from_cd(cd: str) -> str:
    if not cd:
        return ""
    m = re.search(r"filename\*\s*=\s*([^']*)'[^']*'([^;]+)", cd, re.I)
    if m:
        enc = (m.group(1) or "utf-8").strip() or "utf-8"
        try:
            return unquote(m.group(2).strip().strip('"'), encoding=enc, errors="replace")
        except LookupError:
            return unquote(m.group(2).strip().strip('"'))
    m = re.search(r'filename\s*=\s*"((?:[^"\\]|\\.)*)"', cd, re.I)
    if m:
        raw = m.group(1).replace('\\"', '"')
    else:
        m = re.search(r"filename\s*=\s*([^;]+)", cd, re.I)
        raw = m.group(1).strip() if m else ""
    if not raw:
        return ""
    # many servers send UTF-8 bytes in latin-1 headers
    try:
        raw = raw.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        pass
    return unquote(raw) if "%" in raw else raw


def filename_from_url(url: str) -> str:
    path = urlparse(url).path
    base = unquote(os.path.basename(path.rstrip("/")))
    return base


def guess_filename(url: str, headers=None, fallback: str = "download") -> str:
    headers = headers or {}
    name = filename_from_cd(headers.get("Content-Disposition", ""))
    if not name:
        name = filename_from_url(url)
    ctype = (headers.get("Content-Type") or "").split(";")[0].strip().lower()
    if not name:
        name = fallback
    if "." not in name and ctype and ctype not in ("application/octet-stream", "binary/octet-stream"):
        ext = mimetypes.guess_extension(ctype) or ""
        if ext == ".htm":
            ext = ".html"
        name += ext
    return sanitize_filename(name, fallback)


def unique_path(path: str) -> str:
    if not os.path.exists(path) and not os.path.exists(path + ".fdmpart"):
        return path
    folder, base = os.path.split(path)
    stem, dot, ext = base.rpartition(".")
    if not dot:
        stem, ext = base, ""
    i = 1
    while True:
        cand = os.path.join(folder, f"{stem} ({i}){'.' + ext if ext else ''}")
        if not os.path.exists(cand) and not os.path.exists(cand + ".fdmpart"):
            return cand
        i += 1


def human_size(n, empty="—") -> str:
    if n is None or n < 0:
        return empty
    units = ["B", "KB", "MB", "GB", "TB"]
    f = float(n)
    for u in units:
        if f < 1024 or u == units[-1]:
            if u == "B":
                return f"{int(f)} B"
            return f"{f:.2f} {u}" if f < 100 else f"{f:.1f} {u}"
        f /= 1024
    return f"{n} B"


def human_speed(bps) -> str:
    if not bps or bps <= 0:
        return ""
    return human_size(bps) + "/s"


def human_time(sec) -> str:
    if sec is None or sec < 0 or sec == float("inf"):
        return ""
    sec = int(sec)
    if sec < 60:
        return f"{sec} sec"
    m, s = divmod(sec, 60)
    if m < 60:
        return f"{m} min {s:02d} sec"
    h, m = divmod(m, 60)
    if h < 24:
        return f"{h} hr {m:02d} min"
    d, h = divmod(h, 24)
    return f"{d} d {h} hr"


def cookie_header(cookies, url: str) -> str:
    """Build a Cookie header from extension cookie objects matching the url."""
    if not cookies:
        return ""
    host = (urlparse(url).hostname or "").lower()
    parts = []
    for c in cookies:
        try:
            dom = (c.get("domain") or "").lstrip(".").lower()
            if dom and not (host == dom or host.endswith("." + dom)):
                continue
            parts.append(f"{c['name']}={c['value']}")
        except Exception:
            continue
    return "; ".join(parts)


def write_netscape_cookies(cookies, path: str):
    lines = ["# Netscape HTTP Cookie File", ""]
    for c in cookies or []:
        try:
            domain = c.get("domain") or ""
            host_only = c.get("hostOnly", False)
            if not host_only and not domain.startswith("."):
                domain = "." + domain
            flag = "FALSE" if host_only else "TRUE"
            secure = "TRUE" if c.get("secure") else "FALSE"
            exp = int(c.get("expirationDate") or 0)
            lines.append("\t".join([domain, flag, c.get("path") or "/", secure, str(exp), c["name"], c["value"]]))
        except Exception:
            continue
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


class RateLimiter:
    """Token bucket shared between threads. rate in bytes/sec, 0 = unlimited."""

    def __init__(self, rate: float = 0):
        self.rate = rate
        self._lock = threading.Lock()
        self._allowance = 0.0
        self._last = time.monotonic()

    def set_rate(self, rate: float):
        with self._lock:
            self.rate = max(0, rate)
            self._allowance = 0.0
            self._last = time.monotonic()

    def consume(self, n: int, stop: threading.Event | None = None):
        if self.rate <= 0:
            return
        with self._lock:
            rate = self.rate
            if rate <= 0:
                return
            now = time.monotonic()
            self._allowance = min(rate * 0.5, self._allowance + (now - self._last) * rate)
            self._last = now
            self._allowance -= n
            deficit = -self._allowance
        if deficit > 0:
            wait = deficit / rate
            end = time.monotonic() + wait
            while True:
                left = end - time.monotonic()
                if left <= 0 or (stop is not None and stop.is_set()):
                    break
                time.sleep(min(left, 0.1))


def make_session(settings, item=None) -> requests.Session:
    s = requests.Session()
    s.trust_env = settings.get("proxy_mode") == "system"
    proxies = settings.proxies()
    if proxies:
        s.proxies.update(proxies)
    adapter = requests.adapters.HTTPAdapter(pool_connections=4, pool_maxsize=40, max_retries=0)
    s.mount("http://", adapter)
    s.mount("https://", adapter)
    return s


def request_headers(settings, item, url=None) -> dict:
    url = url or item.url
    h = {
        "User-Agent": item.user_agent or settings.get("user_agent") or DEFAULT_UA,
        "Accept": "*/*",
        "Accept-Encoding": "identity",
        "Connection": "keep-alive",
    }
    if item.referer:
        h["Referer"] = item.referer
    ck = cookie_header(item.cookies, url)
    if ck:
        h["Cookie"] = ck
    return h


def request_auth(settings, item):
    if item.auth_user:
        return (item.auth_user, item.auth_pass or "")
    found = settings.login_for(item.url)
    return found
