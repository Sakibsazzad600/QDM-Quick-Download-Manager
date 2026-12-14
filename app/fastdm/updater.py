"""Checks GitHub Releases for a newer QDM and installs it."""
from __future__ import annotations

import logging
import os
import re
import subprocess
import sys

import requests

from . import GITHUB_REPO, __version__
from .config import IS_WINDOWS, TEMP_DIR
from .netutil import DEFAULT_UA

log = logging.getLogger("fastdm.updater")

API = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"


def _ver(v: str):
    nums = re.findall(r"\d+", v or "")
    return tuple(int(n) for n in nums[:4]) or (0,)


WEB_LATEST = f"https://github.com/{GITHUB_REPO}/releases/latest"


def _check_web(timeout=15):
    """Without the API: github.com/<repo>/releases/latest redirects to .../tag/v1.2.3.

    The API allows only 60 checks an hour per internet address, and many people share one
    address (mobile data, most ISPs here), so it often answers "rate limit exceeded"."""
    r = requests.head(WEB_LATEST, timeout=timeout, allow_redirects=False, headers={"User-Agent": DEFAULT_UA})
    loc = r.headers.get("Location") or ""
    m = re.search(r"/releases/tag/(v?[\d.]+)", loc)
    if not m:
        raise RuntimeError("GitHub did not say which version is the latest")
    tag = m.group(1)
    if _ver(tag) <= _ver(__version__):
        return None
    v = tag.lstrip("v")
    return {
        "version": v,
        "notes": "",
        "url": f"https://github.com/{GITHUB_REPO}/releases/download/{tag}/QDM-Setup-{v}.exe",
        "size": 0,
        "page": f"https://github.com/{GITHUB_REPO}/releases/tag/{tag}",
    }


def check(timeout=15):
    """Returns dict(version, notes, url, size, page) if a newer release exists, else None."""
    try:
        return _check_api(timeout)
    except Exception as e:
        log.info("update check through the API failed (%s); trying the web page", e)
        return _check_web(timeout)


def _check_api(timeout=15):
    r = requests.get(API, timeout=timeout, headers={"User-Agent": DEFAULT_UA, "Accept": "application/vnd.github+json"})
    if r.status_code == 404:
        return None
    r.raise_for_status()
    data = r.json()
    tag = data.get("tag_name") or ""
    if _ver(tag) <= _ver(__version__):
        return None
    asset = next(
        (a for a in data.get("assets", []) if re.match(r"QDM-Setup.*\.exe$", a.get("name", ""), re.I)), None
    )
    return {
        "version": tag.lstrip("v"),
        "notes": data.get("body") or "",
        "url": asset["browser_download_url"] if asset else "",
        "size": asset.get("size", 0) if asset else 0,
        "page": data.get("html_url") or f"https://github.com/{GITHUB_REPO}/releases",
    }


def download_installer(info, progress=None, cancelled=lambda: False) -> str:
    dest = TEMP_DIR / f"QDM-Setup-{info['version']}.exe"
    with requests.get(info["url"], stream=True, timeout=30, headers={"User-Agent": DEFAULT_UA}) as r:
        r.raise_for_status()
        total = int(r.headers.get("Content-Length") or info.get("size") or 0)
        done = 0
        tmp = str(dest) + ".part"
        with open(tmp, "wb") as f:
            for chunk in r.iter_content(256 * 1024):
                if cancelled():
                    raise RuntimeError("cancelled")
                f.write(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total)
        os.replace(tmp, dest)
    return str(dest)


def run_installer(path: str):
    """Start the installer silently; it closes QDM and starts it again."""
    if not IS_WINDOWS:
        raise RuntimeError("Updates can only be installed on Windows")
    subprocess.Popen([path, "/SILENT", "/SUPPRESSMSGBOXES", "/CLOSEAPPLICATIONS", "/NORESTART", "/RESTARTAPPLICATIONS"],
                     close_fds=True)


def is_frozen():
    return getattr(sys, "frozen", False)
