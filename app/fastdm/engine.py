"""Multi-connection HTTP download engine.

* Splits a file into segments downloaded in parallel over several connections.
* Dynamic segmentation: when a connection finishes it takes over half of the
  biggest remaining segment, so every connection stays busy until the end.
* Pause / resume with segment state persisted in the download item.
* Automatic retries with back-off, per-download and global speed limits.
"""
from __future__ import annotations

import logging
import os
import re
import threading
import time

import requests

from . import models as M
from .models import DownloadItem, Segment
from .netutil import (
    RateLimiter,
    guess_filename,
    make_session,
    request_auth,
    request_headers,
    unique_path,
)

log = logging.getLogger("fastdm.engine")

CHUNK = 64 * 1024
MIN_SEGMENT = 512 * 1024  # never create segments smaller than this
MIN_SPLIT = 1024 * 1024  # only split a segment if it has 2x this remaining


class DownloadError(Exception):
    pass


def _make_sparse(f):
    """On NTFS, mark the file sparse so pre-allocating a big file doesn't zero-fill it first."""
    if os.name != "nt":
        return
    try:
        import ctypes
        import msvcrt
        from ctypes import wintypes

        handle = msvcrt.get_osfhandle(f.fileno())
        returned = wintypes.DWORD()
        ctypes.windll.kernel32.DeviceIoControl(wintypes.HANDLE(handle), 0x000900C4, None, 0, None, 0,
                                               ctypes.byref(returned), None)
    except Exception:
        pass


class ProbeResult:
    def __init__(self):
        self.final_url = ""
        self.size = -1
        self.resumable = False
        self.filename = ""
        self.content_type = ""
        self.status = 0
        self.headers = {}


def probe(session: requests.Session, url: str, headers: dict, auth=None, timeout=25) -> ProbeResult:
    """Find size, resumability and the server's file name."""
    res = ProbeResult()
    h = dict(headers)
    h["Range"] = "bytes=0-"
    r = session.get(url, headers=h, auth=auth, stream=True, timeout=timeout, allow_redirects=True)
    try:
        res.status = r.status_code
        if r.status_code in (401, 403, 404, 410) or r.status_code >= 500:
            raise DownloadError(f"Server answered {r.status_code} {r.reason}")
        if r.status_code not in (200, 206):
            raise DownloadError(f"Unexpected server answer {r.status_code} {r.reason}")
        res.final_url = r.url
        res.headers = dict(r.headers)
        res.content_type = (r.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if r.status_code == 206:
            cr = r.headers.get("Content-Range", "")
            m = re.search(r"/(\d+)\s*$", cr)
            if m:
                res.size = int(m.group(1))
                res.resumable = True
            elif r.headers.get("Content-Length"):
                res.size = int(r.headers["Content-Length"])
        else:
            cl = r.headers.get("Content-Length")
            if cl and cl.isdigit() and not r.headers.get("Content-Encoding"):
                res.size = int(cl)
        res.filename = guess_filename(res.final_url or url, r.headers)
    finally:
        r.close()
    return res


class HttpDownloader:
    """Downloads one DownloadItem in a background thread."""

    def __init__(self, item: DownloadItem, settings, global_limiter: RateLimiter, on_finish=None):
        self.item = item
        self.settings = settings
        self.global_limiter = global_limiter
        self.item_limiter = RateLimiter(item.speed_limit_kbps * 1024)
        self.on_finish = on_finish
        self.stop_event = threading.Event()
        self.thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._busy: set[int] = set()  # ids of segments currently assigned
        self._errors: list[str] = []
        self._fatal: str = ""
        self.workers: list[dict] = []  # live info for the progress window
        self.session: requests.Session | None = None
        self.headers: dict = {}
        self.auth = None
        self.url = item.url

    # ------------------------------------------------------------ control
    def start(self):
        self.thread = threading.Thread(target=self._run_safe, name=f"dl-{self.item.id}", daemon=True)
        self.thread.start()

    def stop(self):
        self.stop_event.set()

    def is_alive(self):
        return bool(self.thread and self.thread.is_alive())

    def set_item_limit(self, kbps: int):
        self.item_limiter.set_rate(max(0, kbps) * 1024)

    # ------------------------------------------------------------- running
    def _run_safe(self):
        item = self.item
        try:
            self._run()
        except DownloadError as e:
            self._set_error(str(e))
        except requests.RequestException as e:
            self._set_error(_friendly_error(e))
        except OSError as e:
            self._set_error(f"Disk error: {e.strerror or e}")
        except Exception as e:  # pragma: no cover - safety net
            log.exception("download crashed")
            self._set_error(f"Unexpected error: {e}")
        finally:
            item.speed = 0
            item.active_connections = 0
            if self.session:
                self.session.close()
            if self.on_finish:
                try:
                    self.on_finish(self)
                except Exception:
                    log.exception("on_finish failed")

    def _set_error(self, msg):
        with self.item.lock:
            if self.stop_event.is_set():
                self.item.status = M.PAUSED
                return
            self.item.status = M.ERROR
            self.item.error = msg
            self.item.message = msg

    def _run(self):
        item = self.item
        s = self.settings
        timeout = int(s.get("timeout") or 25)
        with item.lock:
            item.status = M.CONNECTING
            item.error = ""
            item.message = "Connecting…"
            item.last_try = time.time()
        self.session = make_session(s, item)
        self.headers = request_headers(s, item)
        self.auth = request_auth(s, item)

        # probe with retries
        info = None
        attempts = 0
        while not self.stop_event.is_set():
            try:
                info = probe(self.session, item.url, self.headers, self.auth, timeout)
                break
            except (requests.ConnectionError, requests.Timeout) as e:
                attempts += 1
                if attempts > 4:
                    raise DownloadError(_friendly_error(e))
                item.message = f"Connection failed, retrying ({attempts})…"
                self._sleep(2 * attempts)
        if self.stop_event.is_set() or info is None:
            with item.lock:
                item.status = M.PAUSED
            return
        if info.content_type == "text/html" and info.size != -1 and info.size < 512 * 1024 and item.downloaded == 0:
            # Usually an expired link or a login page instead of the file.
            item.message = "Server sent a web page instead of a file"
        self.url = info.final_url or item.url

        with item.lock:
            if not item.filename:
                item.filename = info.filename
            if not item.folder:
                item.folder = self.settings.folder_for_category(item.category)
            os.makedirs(item.folder, exist_ok=True)
            changed = item.size > 0 and info.size > 0 and info.size != item.size
            if changed or not info.resumable:
                item.segments = []
                item.downloaded = 0
            item.size = info.size
            item.resumable = info.resumable

        if info.resumable and info.size > 0:
            self._download_segmented()
        else:
            self._download_single()

        if self.stop_event.is_set():
            with item.lock:
                item.status = M.PAUSED
                item.message = ""
            return
        self._finalize()

    def _sleep(self, sec):
        end = time.monotonic() + sec
        while time.monotonic() < end and not self.stop_event.is_set():
            time.sleep(0.1)

    # ------------------------------------------------------- segmented mode
    def _download_segmented(self):
        item = self.item
        part = item.part_path
        size = item.size
        if not item.segments or not os.path.exists(part):
            # fresh start: pre-allocate and split
            with open(part, "wb") as f:
                _make_sparse(f)
                f.truncate(size)
            n = max(1, min(int(item.connections or self.settings.get("connections") or 8), 32))
            n = max(1, min(n, size // MIN_SEGMENT or 1))
            step = size // n
            segs = []
            for i in range(n):
                start = i * step
                end = size - 1 if i == n - 1 else (i + 1) * step - 1
                segs.append(Segment(start, end, start))
            with item.lock:
                item.segments = segs
                item.downloaded = 0
        elif os.path.getsize(part) != size:
            with open(part, "r+b") as f:
                f.truncate(size)
        self._update_downloaded()
        with item.lock:
            item.status = M.DOWNLOADING
            item.message = ""

        n_conn = max(1, min(int(item.connections or self.settings.get("connections") or 8), 32))
        threads = []
        self.workers = []
        for i in range(n_conn):
            info = {"n": i + 1, "seg": None, "status": "Connecting", "done": 0}
            self.workers.append(info)
            t = threading.Thread(target=self._worker, args=(info,), daemon=True, name=f"seg-{item.id}-{i}")
            threads.append(t)
            t.start()
            time.sleep(0.05)  # be gentle with servers
        while any(t.is_alive() for t in threads):
            with item.lock:
                item.active_connections = sum(1 for w in self.workers if w["status"] == "Receiving data")
            time.sleep(0.2)
            if self._fatal:
                self.stop_event.set()
        for t in threads:
            t.join()
        self._update_downloaded()
        if self._fatal:
            raise DownloadError(self._fatal)
        if not self.stop_event.is_set():
            left = sum(sg.remaining for sg in item.segments)
            if left > 0:
                raise DownloadError(self._errors[-1] if self._errors else "Download stopped before the end")

    def _next_segment(self):
        """Pick an unassigned segment, or split the biggest busy one."""
        item = self.item
        with self._lock, item.lock:
            free = [s for s in item.segments if s.remaining > 0 and id(s) not in self._busy]
            if free:
                seg = max(free, key=lambda s: s.remaining)
                self._busy.add(id(seg))
                return seg
            busy = [s for s in item.segments if s.remaining > 2 * MIN_SPLIT and id(s) in self._busy]
            if not busy:
                return None
            big = max(busy, key=lambda s: s.remaining)
            mid = big.pos + big.remaining // 2
            new = Segment(mid, big.end, mid)
            big.end = mid - 1
            item.segments.append(new)
            item.segments.sort(key=lambda s: s.start)
            self._busy.add(id(new))
            return new

    def _worker(self, info):
        item = self.item
        max_retries = int(self.settings.get("max_retries") or 20)
        timeout = int(self.settings.get("timeout") or 25)
        f = open(item.part_path, "r+b")
        try:
            while not self.stop_event.is_set():
                seg = self._next_segment()
                if seg is None:
                    info["status"] = "Finished"
                    return
                info["seg"] = seg
                retries = 0
                while seg.remaining > 0 and not self.stop_event.is_set():
                    try:
                        info["status"] = "Connecting"
                        self._fetch_range(seg, f, info, timeout)
                        retries = 0
                    except _FatalError as e:
                        self._fatal = str(e)
                        info["status"] = "Error"
                        return
                    except (requests.RequestException, OSError, DownloadError) as e:
                        retries += 1
                        msg = _friendly_error(e) if isinstance(e, requests.RequestException) else str(e)
                        self._errors.append(msg)
                        if retries > max_retries:
                            info["status"] = "Error"
                            with self._lock:
                                self._busy.discard(id(seg))
                            return
                        info["status"] = f"Retrying ({retries})"
                        self._sleep(min(15, 1.5 * retries))
                with self._lock:
                    self._busy.discard(id(seg))
        finally:
            f.close()

    def _fetch_range(self, seg: Segment, f, info, timeout):
        item = self.item
        h = dict(self.headers)
        h["Range"] = f"bytes={seg.pos}-{seg.end}"
        r = self.session.get(self.url, headers=h, auth=self.auth, stream=True, timeout=timeout)
        try:
            if r.status_code == 200:
                raise _FatalError("Server stopped supporting resume for this link")
            if r.status_code == 416:
                raise DownloadError("Requested range not satisfiable")
            if r.status_code in (401, 403, 404, 410):
                if r.status_code in (403, 410):
                    raise _FatalError(f"Link expired or access denied ({r.status_code}). Use 'Refresh address'.")
                raise _FatalError(f"Server answered {r.status_code} {r.reason}")
            if r.status_code != 206:
                raise DownloadError(f"Server answered {r.status_code}")
            info["status"] = "Receiving data"
            for chunk in r.iter_content(CHUNK):
                if self.stop_event.is_set():
                    return
                if not chunk:
                    continue
                with item.lock:
                    allowed = min(len(chunk), seg.end - seg.pos + 1)
                    if allowed <= 0:
                        return
                    pos = seg.pos
                    seg.pos += allowed
                f.seek(pos)
                f.write(chunk[:allowed] if allowed < len(chunk) else chunk)
                info["done"] += allowed
                self._update_downloaded()
                self.global_limiter.consume(allowed, self.stop_event)
                self.item_limiter.consume(allowed, self.stop_event)
                if seg.remaining <= 0:
                    return
            if seg.remaining > 0:
                raise DownloadError("Connection closed early")
        finally:
            r.close()

    def _update_downloaded(self):
        item = self.item
        with item.lock:
            if item.size > 0:
                item.downloaded = item.size - sum(s.remaining for s in item.segments)

    # ---------------------------------------------------------- single mode
    def _download_single(self):
        """For servers without resume support or unknown size."""
        item = self.item
        timeout = int(self.settings.get("timeout") or 25)
        max_retries = int(self.settings.get("max_retries") or 20)
        info = {"n": 1, "seg": None, "status": "Connecting", "done": 0}
        self.workers = [info]
        retries = 0
        while not self.stop_event.is_set():
            with item.lock:
                item.downloaded = 0
                item.status = M.DOWNLOADING
                item.message = "" if item.size > 0 else "Size unknown"
                item.active_connections = 1
            try:
                r = self.session.get(self.url, headers=self.headers, auth=self.auth, stream=True, timeout=timeout)
                try:
                    if r.status_code >= 400:
                        raise _FatalError(f"Server answered {r.status_code} {r.reason}")
                    info["status"] = "Receiving data"
                    with open(item.part_path, "wb") as f:
                        for chunk in r.iter_content(CHUNK):
                            if self.stop_event.is_set():
                                return
                            if not chunk:
                                continue
                            f.write(chunk)
                            info["done"] += len(chunk)
                            with item.lock:
                                item.downloaded += len(chunk)
                            self.global_limiter.consume(len(chunk), self.stop_event)
                            self.item_limiter.consume(len(chunk), self.stop_event)
                finally:
                    r.close()
                if item.size > 0 and item.downloaded < item.size:
                    raise DownloadError("Connection closed early")
                with item.lock:
                    if item.size <= 0:
                        item.size = item.downloaded
                info["status"] = "Finished"
                return
            except _FatalError:
                raise
            except (requests.RequestException, DownloadError) as e:
                retries += 1
                if retries > max_retries:
                    raise DownloadError(_friendly_error(e) if isinstance(e, requests.RequestException) else str(e))
                info["status"] = f"Retrying ({retries})"
                item.message = "Connection lost – this server can't resume, restarting…"
                self._sleep(min(15, 2 * retries))

    # ------------------------------------------------------------ finishing
    def _finalize(self):
        item = self.item
        part = item.part_path
        target = item.path
        if os.path.exists(target):
            action = self.settings.get("duplicate_action")
            if action == "overwrite":
                try:
                    os.remove(target)
                except OSError:
                    target = unique_path(target)
            else:
                target = unique_path(target)
        for attempt in range(20):
            try:
                os.replace(part, target)
                break
            except PermissionError:
                # antivirus or indexer may still hold the file for a moment
                if attempt == 19:
                    raise
                time.sleep(0.5)
        with item.lock:
            item.filename = os.path.basename(target)
            item.filepath = target
            item.downloaded = item.size if item.size > 0 else item.downloaded
            item.status = M.COMPLETED
            item.completed_at = time.time()
            item.segments = []
            item.message = ""
            item.error = ""


class _FatalError(DownloadError):
    pass


def _friendly_error(e) -> str:
    if isinstance(e, requests.Timeout):
        return "Connection timed out"
    if isinstance(e, requests.exceptions.SSLError):
        return "Secure connection (SSL) failed"
    if isinstance(e, requests.exceptions.ProxyError):
        return "Proxy error – check proxy settings"
    if isinstance(e, requests.ConnectionError):
        return "Could not connect – check your internet connection"
    return str(e) or e.__class__.__name__
