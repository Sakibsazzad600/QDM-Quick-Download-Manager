"""Download manager: owns all downloads, queues, scheduler and persistence.

All public methods are meant to be called from the GUI thread. Worker
threads only report back through a thread-safe event queue that is drained
in tick().
"""
from __future__ import annotations

import json
import logging
import os
import queue as _queue
import shutil
import subprocess
import threading
import time
import uuid
from datetime import datetime, timedelta

from . import models as M
from .config import DOWNLOADS_FILE, IS_WINDOWS, Settings, category_for
from .engine import HttpDownloader
from .media import CREATE_NO_WINDOW, MediaDownloader
from .models import DownloadItem
from .netutil import RateLimiter, unique_path

log = logging.getLogger("fastdm.manager")

MAIN_QUEUE = "main"


def new_queue(name: str, qid: str | None = None) -> dict:
    return {
        "id": qid or uuid.uuid4().hex[:8],
        "name": name,
        "max_parallel": 2,
        "running": False,
        "schedule": {
            "enabled": False,
            "mode": "daily",  # once | daily
            "date": datetime.now().strftime("%Y-%m-%d"),
            "start_time": "02:00",
            "days": [0, 1, 2, 3, 4, 5, 6],  # Monday = 0
            "stop_enabled": False,
            "stop_time": "08:00",
            "after": "none",  # none | exit | sleep | hibernate | shutdown
            "retry_failed": True,
        },
        "last_auto_start": "",
        "last_auto_stop": "",
    }


class Listeners:
    def __init__(self):
        self.added = []
        self.removed = []
        self.completed = []
        self.failed = []
        self.queue_done = []
        self.changed = []

    @staticmethod
    def fire(lst, *a):
        for fn in list(lst):
            try:
                fn(*a)
            except Exception:
                log.exception("listener failed")


class DownloadManager:
    def __init__(self, settings: Settings, path=DOWNLOADS_FILE):
        self.settings = settings
        self.path = path
        self.items: list[DownloadItem] = []
        self.by_id: dict[str, DownloadItem] = {}
        self.downloaders: dict[str, object] = {}
        self.queues: list[dict] = []
        self.limiter = RateLimiter()
        self.on = Listeners()
        self._events: _queue.Queue = _queue.Queue()
        self._dirty = False
        self._last_save = 0.0
        self._speed_state: dict[str, tuple[float, int]] = {}
        self._last_sched_minute = ""
        self.load()
        self.apply_speed_limit()

    # ------------------------------------------------------------ storage
    def load(self):
        try:
            if os.path.exists(self.path):
                data = json.loads(open(self.path, encoding="utf-8").read())
                for d in data.get("items", []):
                    try:
                        it = DownloadItem.from_dict(d)
                        self.items.append(it)
                        self.by_id[it.id] = it
                    except Exception:
                        log.exception("bad item in downloads.json")
                self.queues = data.get("queues") or []
        except Exception:
            log.exception("could not read downloads.json")
            try:
                shutil.copy(self.path, str(self.path) + ".broken")
            except Exception:
                pass
        if not any(q["id"] == MAIN_QUEUE for q in self.queues):
            self.queues.insert(0, new_queue("Main queue", MAIN_QUEUE))
        for q in self.queues:
            q["running"] = False
            base = new_queue(q.get("name", "Queue"), q["id"])
            for k, v in base.items():
                q.setdefault(k, v)
            for k, v in base["schedule"].items():
                q["schedule"].setdefault(k, v)

    def save(self, force=False):
        if not force and not self._dirty:
            return
        data = {"version": 1, "items": [it.to_dict() for it in self.items], "queues": self.queues}
        tmp = str(self.path) + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
            os.replace(tmp, self.path)
            self._dirty = False
            self._last_save = time.time()
        except Exception:
            log.exception("save failed")

    def mark_dirty(self):
        self._dirty = True

    # ------------------------------------------------------------- items
    def add(self, item: DownloadItem, start: bool = True, queue_id: str = "") -> DownloadItem:
        if not item.category or item.category == "Other":
            item.category = category_for(item.filename or item.url.split("?")[0]) if item.kind == M.KIND_HTTP else (
                "Music" if item.media_audio_only else "Video")
        if not item.folder:
            item.folder = self.settings.folder_for_category(item.category)
        if item.filename and item.kind == M.KIND_HTTP and self.settings.get("duplicate_action") == "rename":
            p = unique_path(os.path.join(item.folder, item.filename))
            item.filename = os.path.basename(p)
        item.queue = queue_id or ""
        item.queue_order = time.time()
        self.items.append(item)
        self.by_id[item.id] = item
        self.mark_dirty()
        Listeners.fire(self.on.added, item)
        if start:
            self.start(item)
        return item

    def find_duplicate(self, url: str):
        for it in self.items:
            if it.url == url and it.status != M.COMPLETED:
                return it
        return None

    def is_running(self, item) -> bool:
        d = self.downloaders.get(item.id)
        return bool(d and d.is_alive())

    def start(self, item: DownloadItem):
        if self.is_running(item) or item.status == M.COMPLETED:
            return
        cls = MediaDownloader if item.kind == M.KIND_MEDIA else HttpDownloader
        d = cls(item, self.settings, self.limiter, on_finish=self._on_finish)
        self.downloaders[item.id] = d
        with item.lock:
            item.status = M.CONNECTING
            item.error = ""
            item.message = "Connecting…"
        self._speed_state.pop(item.id, None)
        d.start()
        self.mark_dirty()

    def pause(self, item: DownloadItem):
        d = self.downloaders.get(item.id)
        if d and d.is_alive():
            d.stop()
            with item.lock:
                item.message = "Pausing…"
        elif item.status in (M.QUEUED, M.CONNECTING):
            item.status = M.PAUSED if item.downloaded else M.STOPPED
        self.mark_dirty()

    def restart(self, item: DownloadItem):
        """Download again from scratch."""
        self.pause(item)
        d = self.downloaders.get(item.id)
        if d:
            d.thread and d.thread.join(timeout=5)
        try:
            if os.path.exists(item.part_path):
                os.remove(item.part_path)
        except OSError:
            pass
        with item.lock:
            item.segments = []
            item.downloaded = 0
            item.status = M.STOPPED
            item.completed_at = 0
            if item.kind == M.KIND_HTTP:
                item.size = -1
        self.start(item)

    def remove(self, item: DownloadItem, delete_file: bool = False):
        d = self.downloaders.pop(item.id, None)
        if d and d.is_alive():
            d.stop()
            d.thread and d.thread.join(timeout=5)
        for p in ([item.part_path] if item.filename else []) + ([item.filepath] if delete_file and item.filepath else []):
            try:
                if p and os.path.isfile(p):
                    os.remove(p)
            except OSError:
                pass
        if item in self.items:
            self.items.remove(item)
        self.by_id.pop(item.id, None)
        self.mark_dirty()
        Listeners.fire(self.on.removed, item)

    def pause_all(self):
        for q in self.queues:
            q["running"] = False
        for it in self.items:
            if self.is_running(it) or it.status == M.QUEUED:
                self.pause(it)

    def resume_all(self):
        for it in self.items:
            if it.status in (M.PAUSED, M.ERROR, M.STOPPED) and not it.queue:
                self.start(it)

    def refresh_address(self, item: DownloadItem, url: str, referer: str = "", cookies=None, user_agent: str = ""):
        was_running = self.is_running(item)
        if was_running:
            self.pause(item)
            d = self.downloaders.get(item.id)
            d and d.thread and d.thread.join(timeout=5)
        with item.lock:
            item.url = url
            if referer:
                item.referer = referer
            if cookies is not None:
                item.cookies = cookies
            if user_agent:
                item.user_agent = user_agent
            item.awaiting_refresh = False
            item.error = ""
        self.mark_dirty()
        self.start(item)

    def awaiting_refresh(self):
        return [it for it in self.items if it.awaiting_refresh]

    def downloader(self, item):
        return self.downloaders.get(item.id)

    def apply_speed_limit(self):
        s = self.settings
        rate = (s.get("speed_limit_kbps") or 0) * 1024 if s.get("speed_limit_enabled") else 0
        self.limiter.set_rate(rate)

    def move_to_queue(self, item, queue_id: str):
        item.queue = queue_id or ""
        item.queue_order = time.time()
        if not queue_id and item.status == M.QUEUED:
            item.status = M.STOPPED
        self.mark_dirty()

    # ------------------------------------------------------------ queues
    def queue(self, qid):
        return next((q for q in self.queues if q["id"] == qid), None)

    def add_queue(self, name: str) -> dict:
        q = new_queue(name)
        self.queues.append(q)
        self.mark_dirty()
        return q

    def delete_queue(self, qid):
        if qid == MAIN_QUEUE:
            return
        for it in self.items:
            if it.queue == qid:
                it.queue = MAIN_QUEUE
        self.queues = [q for q in self.queues if q["id"] != qid]
        self.mark_dirty()

    def queue_items(self, qid):
        return sorted([it for it in self.items if it.queue == qid], key=lambda i: i.queue_order)

    def start_queue(self, qid, retry_failed=True):
        q = self.queue(qid)
        if not q:
            return
        q["running"] = True
        q["_retry_failed"] = retry_failed
        for it in self.queue_items(qid):
            if it.status in (M.STOPPED, M.PAUSED) or (retry_failed and it.status == M.ERROR):
                it.status = M.QUEUED
        self._process_queues()

    def stop_queue(self, qid):
        q = self.queue(qid)
        if not q:
            return
        q["running"] = False
        for it in self.queue_items(qid):
            if self.is_running(it):
                self.pause(it)
            elif it.status == M.QUEUED:
                it.status = M.PAUSED if it.downloaded else M.STOPPED

    def reorder(self, qid, item, delta):
        items = self.queue_items(qid)
        if item not in items:
            return
        i = items.index(item)
        j = max(0, min(len(items) - 1, i + delta))
        if i == j:
            return
        items.insert(j, items.pop(i))
        base = time.time() - len(items)
        for k, it in enumerate(items):
            it.queue_order = base + k
        self.mark_dirty()

    def _process_queues(self):
        for q in self.queues:
            if not q.get("running"):
                continue
            items = self.queue_items(q["id"])
            active = [it for it in items if self.is_running(it)]
            waiting = [it for it in items if it.status == M.QUEUED and not self.is_running(it)]
            slots = max(1, int(q.get("max_parallel") or 1)) - len(active)
            for it in waiting[: max(0, slots)]:
                self.start(it)
            if not active and not waiting:
                q["running"] = False
                Listeners.fire(self.on.queue_done, q)

    @staticmethod
    def _starts_on(sc: dict, day: datetime) -> bool:
        return sc.get("mode") == "once" and sc.get("date") == day.strftime("%Y-%m-%d") or (
            sc.get("mode") == "daily" and day.weekday() in (sc.get("days") or []))

    def next_schedule_start(self) -> int:
        """Epoch seconds of the next scheduled queue start (0 = none). QDMAgent wakes QDM for it."""
        now = datetime.now()
        best = 0
        for q in self.queues:
            sc = q.get("schedule") or {}
            if not sc.get("enabled") or not sc.get("start_time"):
                continue
            try:
                hh, mm = (int(x) for x in sc["start_time"].split(":"))
            except (ValueError, AttributeError):
                continue
            for d in range(0, 8):
                day = now + timedelta(days=d)
                at = day.replace(hour=hh, minute=mm, second=0, microsecond=0)
                if at < now - timedelta(minutes=2) or not self._starts_on(sc, day):
                    continue
                if q.get("last_auto_start") == at.strftime("%Y-%m-%d %H:%M"):
                    continue
                t = int(at.timestamp())
                best = t if not best else min(best, t)
                break
        return best

    def _check_schedule(self):
        now = datetime.now()
        minute = now.strftime("%Y-%m-%d %H:%M")
        if minute == self._last_sched_minute:
            return
        self._last_sched_minute = minute
        hm = now.strftime("%H:%M")
        for q in self.queues:
            sc = q.get("schedule") or {}
            if not sc.get("enabled"):
                continue
            # also catch a start time from the last 2 minutes (QDM may just have been woken by the agent)
            for back in (0, 1, 2):
                t = now - timedelta(minutes=back)
                tm = t.strftime("%Y-%m-%d %H:%M")
                if (self._starts_on(sc, t) and sc.get("start_time") == t.strftime("%H:%M")
                        and q.get("last_auto_start") != tm):
                    q["last_auto_start"] = tm
                    log.info("scheduler: starting %s", q["name"])
                    self.start_queue(q["id"], sc.get("retry_failed", True))
                    break
            if sc.get("stop_enabled") and sc.get("stop_time") == hm and q.get("last_auto_stop") != minute:
                q["last_auto_stop"] = minute
                if q.get("running"):
                    log.info("scheduler: stopping %s", q["name"])
                    self.stop_queue(q["id"])

    # -------------------------------------------------------------- tick
    def _on_finish(self, downloader):
        self._events.put(downloader)

    def tick(self):
        """Call every ~0.5 s from the GUI thread."""
        while True:
            try:
                d = self._events.get_nowait()
            except _queue.Empty:
                break
            item = d.item
            if isinstance(d, _ScanDone):
                self.mark_dirty()
                Listeners.fire(self.on.completed, item)
                continue
            if self.downloaders.get(item.id) is d:
                self.downloaders.pop(item.id, None)
            self.mark_dirty()
            if item.status == M.COMPLETED:
                if self.settings.get("virus_scan") and item.filepath and os.path.isfile(item.filepath):
                    self._scan(item)
                else:
                    Listeners.fire(self.on.completed, item)
            elif item.status == M.ERROR:
                Listeners.fire(self.on.failed, item)
        now = time.monotonic()
        for it in self.items:
            if it.id in self.downloaders and it.kind == M.KIND_HTTP:
                prev = self._speed_state.get(it.id)
                if prev:
                    dt = now - prev[0]
                    if dt >= 0.4:
                        inst = max(0, (it.downloaded - prev[1]) / dt)
                        it.speed = inst if it.speed <= 0 else it.speed * 0.6 + inst * 0.4
                        self._speed_state[it.id] = (now, it.downloaded)
                else:
                    self._speed_state[it.id] = (now, it.downloaded)
                if it.speed > 1 and it.size > 0:
                    it.eta = (it.size - it.downloaded) / it.speed
                else:
                    it.eta = -1
        self._check_schedule()
        self._process_queues()
        if self._dirty and time.time() - self._last_save > 4:
            self.save()
        Listeners.fire(self.on.changed)

    def total_speed(self):
        return sum(it.speed for it in self.items if it.id in self.downloaders)

    def active_count(self):
        return sum(1 for it in self.items if self.is_running(it))

    # -------------------------------------------------------- virus scan
    def _scan(self, item):
        item.status = M.SCANNING
        item.message = "Scanning for viruses…"

        def run():
            try:
                code, found = scan_file(self.settings, item.filepath)
                with item.lock:
                    item.status = M.COMPLETED
                    item.message = "Threat found! Check Windows Security." if found else ""
                    if found:
                        item.error = "Virus scanner reported a threat"
            except Exception as e:
                item.status = M.COMPLETED
                item.message = f"Scan failed: {e}"
            self._events.put(_ScanDone(item))

        threading.Thread(target=run, daemon=True).start()

    def shutdown(self):
        for d in list(self.downloaders.values()):
            d.stop()
        for d in list(self.downloaders.values()):
            if d.thread:
                d.thread.join(timeout=3)
        for it in self.items:
            if it.status in M.ACTIVE_STATES or it.status == M.QUEUED:
                it.status = M.PAUSED if it.downloaded else M.STOPPED
        self.save(force=True)


class _ScanDone:
    def __init__(self, item):
        self.item = item


def scan_file(settings, path):
    scanner = settings.get("virus_scanner")
    if scanner:
        args = (settings.get("virus_scanner_args") or '"%1"').replace("%1", path)
        cmd = f'"{scanner}" {args}'
        r = subprocess.run(cmd, capture_output=True, timeout=600, shell=True, creationflags=CREATE_NO_WINDOW)
        return r.returncode, r.returncode != 0
    if not IS_WINDOWS:
        return 0, False
    candidates = [
        os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "Windows Defender", "MpCmdRun.exe"),
    ]
    platform = os.path.join(os.environ.get("ProgramData", r"C:\ProgramData"), "Microsoft", "Windows Defender", "Platform")
    if os.path.isdir(platform):
        for v in sorted(os.listdir(platform), reverse=True):
            candidates.insert(0, os.path.join(platform, v, "MpCmdRun.exe"))
    exe = next((c for c in candidates if os.path.exists(c)), None)
    if not exe:
        return 0, False
    r = subprocess.run([exe, "-Scan", "-ScanType", "3", "-File", path, "-DisableRemediation"],
                       capture_output=True, timeout=900, creationflags=CREATE_NO_WINDOW)
    return r.returncode, r.returncode == 2
