"""Download item model."""
from __future__ import annotations

import copy
import os
import threading
import time
import uuid
from dataclasses import dataclass, field, fields

# statuses
STOPPED = "stopped"  # added, not started (or waiting in a queue)
QUEUED = "queued"  # waiting for a free slot in a running queue
CONNECTING = "connecting"
DOWNLOADING = "downloading"
PAUSED = "paused"
MERGING = "merging"
SCANNING = "scanning"
COMPLETED = "completed"
ERROR = "error"

ACTIVE_STATES = {CONNECTING, DOWNLOADING, MERGING}
UNFINISHED_STATES = {STOPPED, QUEUED, CONNECTING, DOWNLOADING, PAUSED, MERGING, ERROR}

STATUS_LABELS = {
    STOPPED: "Stopped",
    QUEUED: "Queued",
    CONNECTING: "Connecting…",
    DOWNLOADING: "Downloading",
    PAUSED: "Paused",
    MERGING: "Merging…",
    SCANNING: "Scanning…",
    COMPLETED: "Complete",
    ERROR: "Error",
}

KIND_HTTP = "http"
KIND_MEDIA = "media"  # handled by yt-dlp (YouTube, sites, HLS/DASH streams)


@dataclass
class Segment:
    start: int
    end: int  # inclusive
    pos: int  # next byte to download

    @property
    def remaining(self) -> int:
        return max(0, self.end - self.pos + 1)

    def to_list(self):
        return [self.start, self.end, self.pos]

    @classmethod
    def from_list(cls, v):
        return cls(int(v[0]), int(v[1]), int(v[2]))


@dataclass
class DownloadItem:
    url: str
    filename: str = ""
    folder: str = ""
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    kind: str = KIND_HTTP
    size: int = -1
    downloaded: int = 0
    status: str = STOPPED
    resumable: bool = False
    category: str = "Other"
    description: str = ""
    added: float = field(default_factory=time.time)
    completed_at: float = 0.0
    last_try: float = 0.0
    error: str = ""
    referer: str = ""
    page_url: str = ""
    user_agent: str = ""
    cookies: list = field(default_factory=list)  # [{name,value,domain,path,secure,expirationDate}]
    auth_user: str = ""
    auth_pass: str = ""
    queue: str = ""  # queue id or ""
    queue_order: float = 0.0
    speed_limit_kbps: int = 0
    connections: int = 0  # 0 = use global setting
    segments: list = field(default_factory=list)  # list[Segment]
    filepath: str = ""  # final path after completion
    # media (yt-dlp) options
    media_format: str = ""  # yt-dlp -f value or preset key
    media_title: str = ""
    media_thumb: str = ""
    media_alt: list = field(default_factory=list)
    media_name_fixed: bool = False  # output name already made unique for this item  # streams the browser was playing: [{url,type,size,ct}]
    media_audio_only: str = ""  # "", "mp3", "m4a"
    media_playlist: bool = False
    media_subs: bool = False
    # runtime (not persisted)
    speed: float = field(default=0.0, compare=False)
    eta: float = field(default=-1.0, compare=False)
    active_connections: int = field(default=0, compare=False)
    message: str = field(default="", compare=False)
    awaiting_refresh: bool = field(default=False, compare=False)
    lock: threading.RLock = field(default_factory=threading.RLock, repr=False, compare=False)

    RUNTIME = ("speed", "eta", "active_connections", "message", "awaiting_refresh", "lock")

    @property
    def path(self) -> str:
        return os.path.join(self.folder, self.filename) if self.filename else ""

    @property
    def part_path(self) -> str:
        return self.path + ".fdmpart"

    @property
    def progress(self) -> float:
        if self.status == "completed":
            return 1.0
        if self.size and self.size > 0:
            return min(1.0, self.downloaded / self.size)
        return 0.0

    def to_dict(self) -> dict:
        with self.lock:
            d = {}
            for f in fields(self):
                if f.name in self.RUNTIME:
                    continue
                v = getattr(self, f.name)
                if f.name == "segments":
                    v = [s.to_list() for s in v]
                elif isinstance(v, (list, dict)):
                    v = copy.deepcopy(v)
                d[f.name] = v
            if d.get("auth_pass"):
                from .secure import protect

                d["auth_pass"] = protect(d["auth_pass"])
            return d

    @classmethod
    def from_dict(cls, d: dict) -> "DownloadItem":
        known = {f for f in cls.__dataclass_fields__ if f not in cls.RUNTIME}
        kwargs = {k: v for k, v in d.items() if k in known}
        segs = kwargs.pop("segments", []) or []
        if kwargs.get("auth_pass"):
            from .secure import unprotect

            kwargs["auth_pass"] = unprotect(kwargs["auth_pass"])
        item = cls(**kwargs)
        try:
            item.segments = [Segment.from_list(s) for s in segs]
        except Exception:
            item.segments = []
        if item.status in ("connecting", "downloading", "merging", "scanning", "queued"):
            item.status = PAUSED if item.downloaded else STOPPED
        return item
