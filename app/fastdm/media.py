"""Video / streaming downloads through yt-dlp (YouTube, Facebook, HLS, DASH ...).

yt-dlp and ffmpeg are downloaded automatically into the tools folder the
first time they are needed, and yt-dlp keeps itself up to date.
"""
from __future__ import annotations

import io
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import zipfile

import requests

from . import models as M
from .config import IS_WINDOWS, TEMP_DIR, TOOLS_DIR
from .models import DownloadItem
from .netutil import DEFAULT_UA, make_session, sanitize_filename, write_netscape_cookies

log = logging.getLogger("fastdm.media")

YTDLP_URL = "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe"
DENO_URL = "https://github.com/denoland/deno/releases/latest/download/deno-x86_64-pc-windows-msvc.zip"
FFMPEG_URL = "https://github.com/yt-dlp/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip"

CREATE_NO_WINDOW = 0x08000000 if IS_WINDOWS else 0

# Sites where the page itself should go to yt-dlp
MEDIA_SITES = re.compile(
    r"^https?://([a-z0-9-]+\.)*(youtube\.com|youtu\.be|youtube-nocookie\.com|facebook\.com|fb\.watch|instagram\.com|"
    r"tiktok\.com|twitter\.com|x\.com|vimeo\.com|dailymotion\.com|dai\.ly|twitch\.tv|reddit\.com|v\.redd\.it|"
    r"soundcloud\.com|bilibili\.com|ok\.ru|vk\.com|pinterest\.com|linkedin\.com|streamable\.com|bandcamp\.com|"
    r"likee\.video|threads\.net|rumble\.com|kick\.com|mixcloud\.com|ted\.com|9gag\.com|imdb\.com)/",
    re.I,
)
STREAM_URL = re.compile(r"\.(m3u8|mpd)(\?|#|$)", re.I)


def is_media_url(url: str) -> bool:
    return bool(MEDIA_SITES.match(url or "") or STREAM_URL.search(url or ""))


def _exe(name):
    return name + (".exe" if IS_WINDOWS else "")


def ytdlp_cmd() -> list[str] | None:
    p = TOOLS_DIR / _exe("yt-dlp")
    if p.exists():
        return [str(p)]
    found = shutil.which("yt-dlp")
    if found:
        return [found]
    if not getattr(sys, "frozen", False):
        try:
            import yt_dlp  # noqa: F401

            return [sys.executable, "-m", "yt_dlp"]
        except ImportError:
            pass
    return None


def ffmpeg_path() -> str | None:
    p = TOOLS_DIR / _exe("ffmpeg")
    if p.exists():
        return str(p)
    return shutil.which("ffmpeg")


def deno_path() -> str | None:
    p = TOOLS_DIR / _exe("deno")
    if p.exists():
        return str(p)
    return shutil.which("deno")


def _download_file(url, dest, progress=None, settings=None):
    sess = make_session(settings) if settings else requests.Session()
    with sess.get(url, stream=True, timeout=30, headers={"User-Agent": DEFAULT_UA}) as r:
        r.raise_for_status()
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        tmp = str(dest) + ".tmp"
        with open(tmp, "wb") as f:
            for chunk in r.iter_content(256 * 1024):
                f.write(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total)
        os.replace(tmp, dest)


_tool_lock = threading.Lock()


def ensure_ytdlp(settings=None, progress=None) -> list[str]:
    with _tool_lock:
        cmd = ytdlp_cmd()
        if cmd:
            return cmd
        if not IS_WINDOWS:
            raise RuntimeError("yt-dlp is not installed")
        _download_file(YTDLP_URL, TOOLS_DIR / "yt-dlp.exe", progress, settings)
        return [str(TOOLS_DIR / "yt-dlp.exe")]


def ensure_ffmpeg(settings=None, progress=None) -> str | None:
    with _tool_lock:
        p = ffmpeg_path()
        if p:
            return p
        if not IS_WINDOWS:
            return None
        zpath = TEMP_DIR / "ffmpeg.zip"
        _download_file(FFMPEG_URL, zpath, progress, settings)
        with zipfile.ZipFile(zpath) as z:
            for name in z.namelist():
                base = os.path.basename(name)
                if base in ("ffmpeg.exe", "ffprobe.exe"):
                    with z.open(name) as src, open(TOOLS_DIR / base, "wb") as dst:
                        shutil.copyfileobj(src, dst)
        try:
            os.remove(zpath)
        except OSError:
            pass
        return ffmpeg_path()


def ensure_deno(settings=None, progress=None) -> str | None:
    """YouTube needs a JavaScript runtime (Deno) to solve its signature challenges.
    Without it yt-dlp only sees thumbnails and reports "Requested format is not available"."""
    with _tool_lock:
        p = deno_path()
        if p or not IS_WINDOWS:
            return p
        zpath = TEMP_DIR / "deno.zip"
        try:
            _download_file(DENO_URL, zpath, progress, settings)
            with zipfile.ZipFile(zpath) as z:
                for name in z.namelist():
                    if os.path.basename(name) == "deno.exe":
                        with z.open(name) as src, open(TOOLS_DIR / "deno.exe", "wb") as dst:
                            shutil.copyfileobj(src, dst)
        except Exception as e:  # keep going: non-YouTube sites do not need it
            log.warning("could not install deno: %s", e)
        finally:
            try:
                os.remove(zpath)
            except OSError:
                pass
        return deno_path()


def update_ytdlp(settings=None) -> str:
    """Self-update yt-dlp. Returns its output text."""
    cmd = ytdlp_cmd()
    if not cmd:
        ensure_ytdlp(settings)
        return "yt-dlp installed"
    if not cmd[0].lower().endswith("yt-dlp.exe") and cmd[0] != str(TOOLS_DIR / "yt-dlp"):
        return "yt-dlp is managed outside QDM"
    try:
        out = subprocess.run(cmd + ["-U"], capture_output=True, text=True, timeout=180, creationflags=CREATE_NO_WINDOW)
        return (out.stdout or "") + (out.stderr or "")
    except Exception as e:
        return str(e)


def ytdlp_version() -> str:
    cmd = ytdlp_cmd()
    if not cmd:
        return "not installed"
    try:
        out = subprocess.run(cmd + ["--version"], capture_output=True, text=True, timeout=60, creationflags=CREATE_NO_WINDOW)
        return out.stdout.strip() or "unknown"
    except Exception:
        return "unknown"


def _common_args(item: DownloadItem, settings, cookie_file: str | None) -> list[str]:
    args = ["--no-colors", "--encoding", "utf-8", "--no-warnings"]
    ua = item.user_agent or settings.get("user_agent")
    if ua:
        args += ["--user-agent", ua]
    if item.referer:
        args += ["--referer", item.referer]
    if cookie_file:
        args += ["--cookies", cookie_file]
    proxies = settings.proxies()
    if proxies is not None:
        p = proxies.get("https")
        args += ["--proxy", p or ""]
    if item.auth_user:
        args += ["--username", item.auth_user, "--password", item.auth_pass or ""]
    ff = ffmpeg_path()
    if ff:
        args += ["--ffmpeg-location", os.path.dirname(ff)]
    dn = deno_path()
    if dn:
        args += ["--js-runtimes", f"deno:{dn}"]
    # lets yt-dlp fetch its YouTube challenge-solver scripts if the build lacks them
    args += ["--remote-components", "ejs:github"]
    return args


def _cookie_file_for(item: DownloadItem) -> str | None:
    if not item.cookies:
        return None
    path = str(TEMP_DIR / f"cookies-{item.id}.txt")
    write_netscape_cookies(item.cookies, path)
    return path


def fetch_info(item: DownloadItem, settings, timeout=120) -> dict:
    """Run yt-dlp -J and return a simplified description of the media."""
    cmd = ensure_ytdlp(settings)
    if re.search(r"youtu(\.be|be)", item.url or "", re.I):
        ensure_deno(settings)
    cookie_file = _cookie_file_for(item)
    args = cmd + ["-J", "--flat-playlist"] + _common_args(item, settings, cookie_file)
    if not item.media_playlist:
        args.append("--no-playlist")
    args.append(item.url)
    out = subprocess.run(args, capture_output=True, timeout=timeout, creationflags=CREATE_NO_WINDOW)
    stdout = out.stdout.decode("utf-8", "replace")
    if out.returncode != 0 or not stdout.strip():
        err = out.stderr.decode("utf-8", "replace").strip().splitlines()
        log.warning("yt-dlp info failed for %s (deno=%s, cookies=%d):\n%s", item.url, deno_path(),
                    len(item.cookies or []), "\n".join(err[-25:]))
        msg = next((l for l in reversed(err) if "ERROR" in l), err[-1] if err else "yt-dlp failed")
        raise RuntimeError(msg.replace("ERROR: ", ""))
    data = json.loads(stdout)
    return simplify_info(data)


def simplify_info(data: dict) -> dict:
    info = {
        "title": data.get("title") or data.get("id") or "video",
        "thumbnail": data.get("thumbnail") or "",
        "duration": data.get("duration") or 0,
        "uploader": data.get("uploader") or data.get("channel") or "",
        "is_playlist": data.get("_type") == "playlist",
        "entries": len(data.get("entries") or []) if data.get("_type") == "playlist" else 0,
        "extractor": data.get("extractor_key") or "",
        "has_subs": bool(data.get("subtitles")),
        "options": [],
    }
    formats = data.get("formats") or []
    audio = [f for f in formats if f.get("vcodec") == "none" and f.get("acodec") not in (None, "none")]
    best_audio = max((f.get("filesize") or f.get("filesize_approx") or 0 for f in audio), default=0)
    heights = {}
    for f in formats:
        h = f.get("height")
        if not h or f.get("vcodec") in (None, "none"):
            continue
        size = f.get("filesize") or f.get("filesize_approx") or 0
        if f.get("acodec") in (None, "none"):
            size = size + best_audio if size else 0
        prev = heights.get(h)
        if prev is None or size > prev:
            heights[h] = size
    opts = [{"key": "best", "label": "Best quality (auto)", "size": 0}]
    for h in sorted(heights, reverse=True):
        label = f"{h}p"
        if h >= 2160:
            label += " 4K"
        elif h >= 1440:
            label += " 2K"
        elif h >= 720:
            label += " HD"
        opts.append({"key": f"h{h}", "label": label, "size": heights[h]})
    if audio or not formats:
        opts.append({"key": "mp3", "label": "Audio only – MP3", "size": best_audio})
        opts.append({"key": "m4a", "label": "Audio only – M4A (original)", "size": best_audio})
    info["options"] = opts
    return info


def alt_ext(a: dict) -> str:
    ct = (a.get("ct") or "").lower()
    m = re.search(r"\.(mp4|webm|m4a|mp3|mkv|mov|ogg|aac|flv)(\?|$)", a.get("url") or "", re.I)
    if m:
        return m.group(1).lower()
    for k, v in (("webm", "webm"), ("mpeg", "mp3"), ("ogg", "ogg"), ("audio/mp4", "m4a")):
        if k in ct:
            return v
    return "mp4"


def format_args(key: str, container="mp4") -> list[str]:
    if key == "mp3":
        return ["-f", "ba/b", "-x", "--audio-format", "mp3", "--audio-quality", "0"]
    if key == "m4a":
        return ["-f", "ba[ext=m4a]/ba/b", "-x", "--audio-format", "m4a"]
    merge = ["--merge-output-format", container] if container else []
    if key.startswith("h") and key[1:].isdigit():
        h = key[1:]
        return ["-f", f"bv*[height<={h}]+ba/b[height<={h}]/bv*+ba/b", "-S", f"res:{h},ext:mp4:m4a"] + merge
    if key and key not in ("best",):
        return ["-f", key] + merge
    return ["-f", "bv*+ba/b", "-S", "ext:mp4:m4a"] + merge


_PROGRESS = re.compile(r"^FDMP\s+(\S+)\|(\S*)\|(\S*)\|(\S*)\|(\S*)\|(\S*)")


def _num(v):
    try:
        if v in ("", "NA", "None"):
            return None
        return float(v)
    except ValueError:
        return None


class MediaDownloader:
    """Runs yt-dlp for one item and translates its progress output."""

    def __init__(self, item: DownloadItem, settings, global_limiter=None, on_finish=None):
        self.item = item
        self.settings = settings
        self.on_finish = on_finish
        self.stop_event = threading.Event()
        self.thread = None
        self.proc: subprocess.Popen | None = None
        self.workers = []
        self._phase = 0
        self._phase_base = 0

    def start(self):
        self.thread = threading.Thread(target=self._run_safe, daemon=True, name=f"media-{self.item.id}")
        self.thread.start()

    def stop(self):
        self.stop_event.set()
        self._kill()

    def is_alive(self):
        return bool(self.thread and self.thread.is_alive())

    def set_item_limit(self, kbps):
        pass  # applied on next start (yt-dlp --limit-rate)

    def _kill(self):
        p = self.proc
        if p and p.poll() is None:
            try:
                if IS_WINDOWS:
                    subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True, creationflags=CREATE_NO_WINDOW)
                else:
                    p.terminate()
            except Exception:
                pass

    def _run_safe(self):
        item = self.item
        try:
            self._run()
        except Exception as e:
            log.exception("media download failed")
            with item.lock:
                if self.stop_event.is_set():
                    item.status = M.PAUSED
                else:
                    item.status = M.ERROR
                    item.error = str(e)
                    item.message = str(e)
        finally:
            item.speed = 0
            item.active_connections = 0
            if self.on_finish:
                try:
                    self.on_finish(self)
                except Exception:
                    log.exception("on_finish failed")

    def _run(self):
        item = self.item
        s = self.settings
        with item.lock:
            item.status = M.CONNECTING
            item.message = "Preparing video downloader…"
            item.error = ""
            item.last_try = time.time()

        def tool_progress(done, total):
            item.message = f"Installing video tools… {int(done * 100 / total) if total else 0}%"

        cmd = ensure_ytdlp(s, tool_progress)
        if re.search(r"youtu(\.be|be)", item.url or "", re.I):
            ensure_deno(s, tool_progress)
        if item.media_audio_only or "+" in format_args(item.media_format or "best")[1]:
            ensure_ffmpeg(s, tool_progress)
        if self.stop_event.is_set():
            item.status = M.PAUSED
            return
        if not item.folder:
            item.folder = s.folder_for_category("Music" if item.media_audio_only else "Video")
        os.makedirs(item.folder, exist_ok=True)

        cookie_file = _cookie_file_for(item)
        key = item.media_audio_only or item.media_format or "best"
        conns = int(item.connections or s.get("connections") or 8)
        if item.filename and not item.media_playlist:
            stem = os.path.splitext(item.filename)[0]
            if not item.media_name_fixed:
                # Many Facebook/Instagram videos share a title ("Facebook", "Video by …"). With the same
                # name yt-dlp says "already downloaded" and hands back the OLD file, so pick a free name once.
                stem = unique_stem(item.folder, stem)
                item.filename = stem + os.path.splitext(item.filename)[1]
                item.media_name_fixed = True
            out_tmpl = os.path.join(item.folder, stem.replace("%", "%%") + ".%(ext)s")
        elif item.media_playlist:
            out_tmpl = os.path.join(item.folder, "%(playlist_title,playlist|Playlist)s", "%(playlist_index)03d - %(title).150B.%(ext)s")
        else:
            out_tmpl = os.path.join(item.folder, "%(title).120B [%(id)s].%(ext)s")
        args = cmd + _common_args(item, s, cookie_file) + format_args(key, s.get("video_container") or "mp4")
        args += [
            "--newline", "--progress", "--continue", "--no-mtime", "--windows-filenames",
            "-N", str(max(1, min(conns, 16))),
            "--progress-template",
            "download:FDMP %(info.playlist_index|1)s|%(progress.downloaded_bytes)s|%(progress.total_bytes)s|"
            "%(progress.total_bytes_estimate)s|%(progress.speed)s|%(progress.eta)s",
            "-O", "after_move:FDMFILE %(filepath)s",
            "-o", out_tmpl,
        ]
        limit = item.speed_limit_kbps or (s.get("speed_limit_kbps") if s.get("speed_limit_enabled") else 0)
        if limit:
            args += ["--limit-rate", f"{int(limit)}K"]
        if item.media_subs:
            args += ["--write-subs", "--sub-langs", "en.*,bn.*", "--embed-subs"]
        args.append("--yes-playlist" if item.media_playlist else "--no-playlist")
        args.append(item.url)

        with item.lock:
            item.status = M.DOWNLOADING
            item.message = ""
        files = []
        last_err = ""
        self.proc = subprocess.Popen(
            args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=CREATE_NO_WINDOW,
            cwd=str(TEMP_DIR),
        )
        self.workers = [{"n": 1, "seg": None, "status": "Receiving data", "done": 0}]
        last_total = 0
        for raw in io.TextIOWrapper(self.proc.stdout, encoding="utf-8", errors="replace"):
            line = raw.strip()
            if self.stop_event.is_set():
                break
            m = _PROGRESS.match(line)
            if m:
                done = _num(m.group(2)) or 0
                total = _num(m.group(3)) or _num(m.group(4)) or 0
                speed = _num(m.group(5)) or 0
                eta = _num(m.group(6))
                if total and last_total and abs(total - last_total) > 0.3 * last_total and done < 0.05 * total:
                    # new stream (e.g. audio after video)
                    self._phase_base += last_total
                with item.lock:
                    last_total = total or last_total
                    item.size = int(self._phase_base + total) if total else -1
                    item.downloaded = int(self._phase_base + done)
                    item.speed = speed
                    item.eta = eta if eta is not None else -1
                    item.active_connections = conns
                    item.status = M.DOWNLOADING
                continue
            if line.startswith("FDMFILE "):
                files.append(line[8:].strip())
                continue
            if line.startswith("[Merger]") or line.startswith("[ExtractAudio]") or line.startswith("[VideoConvertor]"):
                with item.lock:
                    item.status = M.MERGING
                    item.message = "Merging video and audio…" if "Merger" in line else "Converting…"
            elif line.startswith("ERROR:"):
                last_err = line[6:].strip()
            elif line.startswith("[download] Destination:") and not item.filename:
                pass
        self.proc.wait()
        if cookie_file:
            try:
                os.remove(cookie_file)
            except OSError:
                pass
        if self.stop_event.is_set():
            with item.lock:
                item.status = M.PAUSED
                item.speed = 0
            return
        if self.proc.returncode != 0 and not files:
            msg = last_err or f"yt-dlp exited with code {self.proc.returncode}"
            if "Requested format is not available" in msg and not deno_path():
                msg += " (video helper missing - restart QDM and retry)"
            raise RuntimeError(msg)
        final = files[-1] if files else ""
        with item.lock:
            if final:
                item.filepath = final
                item.filename = os.path.basename(final) if not item.media_playlist else (item.filename or item.media_title or "Playlist")
                if not item.media_playlist:
                    item.folder = os.path.dirname(final)
                try:
                    if not item.media_playlist:
                        item.size = os.path.getsize(final)
                except OSError:
                    pass
            item.downloaded = item.size if item.size > 0 else item.downloaded
            item.status = M.COMPLETED
            item.completed_at = time.time()
            item.message = ""
            item.error = ""


_PARTIAL = (".part", ".ytdl", ".temp", ".frag")


def unique_stem(folder: str, stem: str) -> str:
    """A file-name stem not used by any finished file in folder ("name", "name (2)", …).

    Unfinished yt-dlp files (.part, .ytdl …) of the same item do not count, so a paused
    download still resumes into its own file.
    """
    try:
        names = os.listdir(folder)
    except OSError:
        return stem

    def taken(st):
        low = st.lower() + "."
        for n in names:
            nl = n.lower()
            if nl.startswith(low) and not any(x in nl[len(low) - 1:] for x in _PARTIAL):
                return True
        return False

    if not taken(stem):
        return stem
    n = 2
    while taken(f"{stem} ({n})"):
        n += 1
    return f"{stem} ({n})"


def suggested_media_name(info: dict, key: str) -> str:
    title = sanitize_filename(info.get("title") or "video")
    if key == "mp3":
        return title + ".mp3"
    if key == "m4a":
        return title + ".m4a"
    return title + ".mp4"
