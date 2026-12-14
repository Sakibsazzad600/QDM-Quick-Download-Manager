"""Paths, settings and file-type helpers."""
from __future__ import annotations

import json
import os
import sys
import threading
from pathlib import Path

from . import APP_NAME, LEGACY_NAME, SERVER_PORT

IS_WINDOWS = sys.platform.startswith("win")


def _base_data_dir() -> Path:
    if os.environ.get("FASTDM_DATA_DIR"):
        return Path(os.environ["FASTDM_DATA_DIR"])
    if IS_WINDOWS:
        root = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    else:
        root = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    new, old = root / APP_NAME, root / LEGACY_NAME
    if not new.exists() and old.is_dir():
        # the app used to be called FastDM: keep the download list, settings and video tools
        try:
            os.replace(old, new)
        except OSError:
            import shutil

            try:
                shutil.copytree(old, new)
            except OSError:
                pass
    return new


DATA_DIR = _base_data_dir()
TOOLS_DIR = DATA_DIR / "tools"
TEMP_DIR = DATA_DIR / "temp"
DOWNLOADS_FILE = DATA_DIR / "downloads.json"
SETTINGS_FILE = DATA_DIR / "settings.json"
LOG_FILE = DATA_DIR / "qdm.log"

for _d in (DATA_DIR, TOOLS_DIR, TEMP_DIR):
    _d.mkdir(parents=True, exist_ok=True)


def resource_path(rel: str) -> Path:
    """Path to a bundled resource (works for PyInstaller builds too)."""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base) / rel
    return Path(__file__).resolve().parent.parent / rel


def default_download_dir() -> str:
    if IS_WINDOWS:
        try:
            import ctypes
            from ctypes import wintypes

            # FOLDERID_Downloads
            guid = ctypes.c_char_p(b"\x90\xe2\x4d\x37\x3f\x12\x65\x45\x91\x64\x39\xc4\x92\x5e\x46\x7b")
            ptr = ctypes.c_wchar_p()
            if ctypes.windll.shell32.SHGetKnownFolderPath(guid, 0, None, ctypes.byref(ptr)) == 0:
                path = ptr.value
                ctypes.windll.ole32.CoTaskMemFree(ptr)
                if path:
                    return path
        except Exception:
            pass
    return str(Path.home() / "Downloads")


# ---------------------------------------------------------------- categories
CATEGORIES = {
    "Compressed": ["zip", "rar", "7z", "tar", "gz", "gzip", "bz2", "xz", "z", "arj", "lzh", "ace", "cab", "sit", "sitx", "sea", "iso", "img", "zst"],
    "Documents": ["pdf", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "pps", "txt", "rtf", "odt", "ods", "odp", "epub", "csv", "dwg", "dxf", "md", "chm"],
    "Music": ["mp3", "wav", "wma", "aac", "m4a", "flac", "ogg", "opus", "aif", "aiff", "ra", "mpa", "mid"],
    "Programs": ["exe", "msi", "msu", "apk", "apks", "xapk", "bat", "cmd", "dmg", "pkg", "deb", "rpm", "appimage", "jar", "bin", "appx", "msix"],
    "Video": ["mp4", "mkv", "avi", "mov", "wmv", "flv", "webm", "m4v", "mpg", "mpeg", "mpe", "3gp", "ogv", "ts", "asf", "rm", "rmvb", "qt", "m3u8"],
    "Images": ["jpg", "jpeg", "png", "gif", "webp", "bmp", "tif", "tiff", "svg", "ico", "heic", "psd"],
}
CATEGORY_ORDER = ["Compressed", "Documents", "Music", "Programs", "Video", "Images", "Other"]

DEFAULT_CAPTURE_EXTS = sorted(
    set(
        "3gp 7z aac ace aif apk arj asf avi bin bz2 exe gz gzip img iso lzh m4a m4v mkv mov mp3 mp4 mpa mpe mpeg "
        "mpg msi msu ogg ogv pdf pps ppt pptx qt ra rar rm rmvb sea sit sitx tar tif tiff wav wma wmv z zip "
        "doc docx xls xlsx flac webm opus xz zst dmg deb rpm torrent epub apks xapk jar cab appx msix".split()
    )
)


def file_ext(name: str) -> str:
    base = os.path.basename(name or "")
    if "." not in base:
        return ""
    return base.rsplit(".", 1)[-1].lower()


def category_for(name: str) -> str:
    ext = file_ext(name)
    for cat, exts in CATEGORIES.items():
        if ext in exts:
            return cat
    return "Other"


# ------------------------------------------------------------------ settings
DEFAULTS = {
    "download_dir": "",  # filled with default_download_dir() at load
    "category_subfolders": True,
    "category_dirs": {},  # optional override per category
    "connections": 8,
    "max_retries": 20,
    "timeout": 25,
    "speed_limit_kbps": 0,  # global, 0 = unlimited
    "speed_limit_enabled": False,
    "clipboard_monitor": True,
    "capture_exts": DEFAULT_CAPTURE_EXTS,
    "excluded_sites": [],
    "browser_capture": True,
    "show_info_dialog": True,  # show "Download File Info" before starting
    "show_progress_dialog": True,
    "show_complete_dialog": True,  # (old setting, replaced by done_notice)
    "done_notice": "box",  # when a download finishes: box (middle, like IDM) | corner (small notification) | off
    "keep_awake": True,  # stop the PC sleeping while something is downloading
    "play_sound": True,
    "minimize_to_tray": True,
    "start_with_windows": True,
    "language": "en",  # interface language code (en, bn, or a file in <data>/languages)
    "theme": "dark",  # dark | light
    "proxy_mode": "system",  # none | system | manual
    "proxy_type": "http",  # http | socks5
    "proxy_host": "",
    "proxy_port": 8080,
    "proxy_user": "",
    "proxy_pass": "",
    "user_agent": "",
    "server_port": SERVER_PORT,
    "virus_scan": False,
    "virus_scanner": "",  # empty = Windows Defender
    "virus_scanner_args": "",
    "video_default_quality": "best",
    "video_container": "mp4",
    "auto_update_ytdlp": True,
    "check_app_updates": True,
    "last_ytdlp_update": 0,
    "duplicate_action": "ask",  # ask | rename | overwrite
    "logins": [],  # [{"site": "example.com", "user": "...", "password": "..."}]
    "queues": [],  # stored by manager
    "window_geometry": "",
    "column_state": "",
    "sidebar_width": 210,
}


class Settings:
    """Thread-safe JSON-backed settings."""

    def __init__(self, path: Path = SETTINGS_FILE):
        self.path = path
        self._lock = threading.RLock()
        self.data = dict(DEFAULTS)
        self.load()

    def load(self):
        with self._lock:
            try:
                if self.path.exists():
                    loaded = json.loads(self.path.read_text("utf-8"))
                    if isinstance(loaded, dict):
                        self.data.update(loaded)
            except Exception:
                pass
            if not self.data.get("download_dir"):
                self.data["download_dir"] = default_download_dir()

    def save(self):
        with self._lock:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), "utf-8")
            os.replace(tmp, self.path)

    def get(self, key, default=None):
        with self._lock:
            return self.data.get(key, DEFAULTS.get(key, default))

    def set(self, key, value):
        with self._lock:
            self.data[key] = value

    def __getitem__(self, key):
        return self.get(key)

    def __setitem__(self, key, value):
        self.set(key, value)

    # ---- helpers
    def folder_for_category(self, category: str) -> str:
        override = (self.get("category_dirs") or {}).get(category)
        if override:
            return override
        base = self.get("download_dir") or default_download_dir()
        if self.get("category_subfolders") and category:
            return os.path.join(base, category)
        return base

    def proxies(self):
        mode = self.get("proxy_mode")
        if mode == "none":
            return {"http": None, "https": None}
        if mode == "manual" and self.get("proxy_host"):
            scheme = "socks5h" if self.get("proxy_type") == "socks5" else "http"
            auth = ""
            if self.get("proxy_user"):
                from urllib.parse import quote

                from .secure import unprotect

                auth = f"{quote(self.get('proxy_user'))}:{quote(unprotect(self.get('proxy_pass') or ''))}@"
            url = f"{scheme}://{auth}{self.get('proxy_host')}:{self.get('proxy_port')}"
            return {"http": url, "https": url}
        return None  # system / environment

    def login_for(self, url: str):
        from urllib.parse import urlparse

        host = (urlparse(url).hostname or "").lower()
        for entry in self.get("logins") or []:
            site = (entry.get("site") or "").lower().strip()
            if site and (host == site or host.endswith("." + site)):
                from .secure import unprotect

                return entry.get("user") or "", unprotect(entry.get("password") or "")
        return None
