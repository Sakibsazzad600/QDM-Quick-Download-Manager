"""Render the main window and dialogs to PNG files (for visual review)."""
import os
import sys
import tempfile
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["FASTDM_DATA_DIR"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

from PySide6.QtCore import QTimer  # noqa
from PySide6.QtWidgets import QApplication  # noqa

OUT = sys.argv[1] if len(sys.argv) > 1 else "/tmp/shots"
THEME = sys.argv[2] if len(sys.argv) > 2 else "dark"
os.makedirs(OUT, exist_ok=True)

app = QApplication(sys.argv)
app.setStyle("Fusion")
from fastdm.config import Settings  # noqa

s = Settings()
s["theme"] = THEME
s["download_dir"] = tempfile.mkdtemp()
s.save()

from fastdm import models as M  # noqa
from fastdm.app import Controller  # noqa
from fastdm.models import DownloadItem, Segment  # noqa

ctl = Controller(app)
m = ctl.manager
now = time.time()
demo = [
    ("ubuntu-24.04.1-desktop-amd64.iso", "https://releases.ubuntu.com/24.04/ubuntu-24.04.1-desktop-amd64.iso", 6_114_656_256, 0.62, M.DOWNLOADING, 9.4e6, "Compressed"),
    ("Interstellar Trailer 4K.mp4", "https://www.youtube.com/watch?v=zSWdZVtXT7E", 412_000_000, 0.33, M.DOWNLOADING, 4.1e6, "Video"),
    ("AutoCAD_2025_English_win_64bit.exe", "https://dl.example.com/autocad.exe", 2_400_000_000, 0.18, M.PAUSED, 0, "Programs"),
    ("CE315 Concrete Design Notes.pdf", "https://drive.example.com/notes.pdf", 18_400_000, 1.0, M.COMPLETED, 0, "Documents"),
    ("Arijit Singh - Tum Hi Ho.mp3", "https://music.example.com/tum-hi-ho.mp3", 8_900_000, 1.0, M.COMPLETED, 0, "Music"),
    ("project-assets.zip", "https://files.example.com/project-assets.zip", 940_000_000, 0.0, M.QUEUED, 0, "Compressed"),
    ("wallpaper-pack.rar", "https://cdn.example.com/wallpaper-pack.rar", 120_000_000, 0.41, M.ERROR, 0, "Compressed"),
    ("Python-3.13.1-amd64.exe", "https://www.python.org/ftp/python/3.13.1/python-3.13.1-amd64.exe", 27_300_000, 1.0, M.COMPLETED, 0, "Programs"),
]
for i, (name, url, size, prog, st, speed, cat) in enumerate(demo):
    it = DownloadItem(url=url, filename=name, size=size, category=cat)
    it.downloaded = int(size * prog)
    it.status = st
    it.speed = speed
    it.eta = (size - it.downloaded) / speed if speed else -1
    it.added = now - (len(demo) - i) * 3600
    if st == M.ERROR:
        it.error = "Link expired or access denied (403). Use 'Refresh address'."
    if st == M.QUEUED:
        it.queue = "main"
    if "youtube" in url:
        it.kind = M.KIND_MEDIA
        it.media_title = "Interstellar – Official Trailer"
    if st == M.COMPLETED:
        it.filepath = os.path.join(s["download_dir"], name)
    m.items.append(it)
    m.by_id[it.id] = it
    ctl.window.model._added(it)

w = ctl.window
w.resize(1280, 760)
w.show()
w._update_empty()
w.table.selectRow(0)


def shot(widget, name):
    app.processEvents()
    widget.grab().save(os.path.join(OUT, f"{name}-{THEME}.png"))


def run():
    w.refresh()
    shot(w, "main")
    from fastdm.ui.dialogs import CompleteDialog, DownloadInfoDialog, ProgressDialog, BatchDialog, LinksDialog
    from fastdm.ui.queues_dialog import QueuesDialog
    from fastdm.ui.settings_dialog import SettingsDialog

    it = m.items[0]
    seg_size = it.size // 8
    it.segments = []
    for k in range(8):
        st = k * seg_size
        en = it.size - 1 if k == 7 else (k + 1) * seg_size - 1
        it.segments.append(Segment(st, en, st + int((en - st) * (0.4 + 0.07 * k))))
    it.resumable = True
    pd = ProgressDialog(ctl, it)
    pd.show()
    pd.refresh()
    pd.adjustSize()
    shot(pd, "progress")
    pd.timer.stop()

    di = DownloadInfoDialog(ctl, DownloadItem(url="https://example.com/files/Setup-Tool-v2.zip", filename="Setup-Tool-v2.zip"))
    di.show()
    di.size_pill.setText("245.3 MB")
    di.resume_pill.setText("Resume supported")
    di.resume_pill.show()
    di.adjustSize()
    shot(di, "info")

    cd = CompleteDialog(ctl, m.items[3])
    cd.show()
    cd.adjustSize()
    shot(cd, "complete")

    qd = QueuesDialog(ctl)
    qd.show()
    shot(qd, "queues")

    sd = SettingsDialog(ctl)
    sd.show()
    shot(sd, "settings")
    sd.nav.setCurrentRow(3)
    shot(sd, "settings-browser")

    bd = BatchDialog(ctl, text="https://example.com/a.zip\nhttps://example.com/b.zip")
    bd.show()
    shot(bd, "batch")

    ld = LinksDialog(ctl, [{"url": f"https://example.com/files/file{i}.{e}"} for i, e in enumerate(["mp4", "zip", "pdf", "mp3", "exe", "html", "jpg"])])
    ld.show()
    shot(ld, "links")

    from fastdm.ui.dialogs import MediaDialog
    from fastdm.models import KIND_MEDIA

    md = MediaDialog.__new__(MediaDialog)
    # build without network: monkeypatch loader
    import fastdm.ui.dialogs as D
    orig = D.run_bg
    D.run_bg = lambda *a, **k: None
    md.__init__(ctl, DownloadItem(url="https://www.youtube.com/watch?v=abc", kind=KIND_MEDIA))
    D.run_bg = orig
    md._loaded({"title": "Interstellar – Official Trailer (4K)", "thumbnail": "", "duration": 155, "uploader": "Warner Bros.",
                "is_playlist": False, "entries": 0, "extractor": "Youtube", "options": [
                    {"key": "best", "label": "Best quality (auto)", "size": 0},
                    {"key": "h2160", "label": "2160p 4K", "size": 512_000_000},
                    {"key": "h1080", "label": "1080p HD", "size": 120_000_000},
                    {"key": "h720", "label": "720p HD", "size": 64_000_000},
                    {"key": "h360", "label": "360p", "size": 18_000_000},
                    {"key": "mp3", "label": "Audio only – MP3", "size": 3_000_000},
                ]}, None)
    md.show()
    shot(md, "media")

    from fastdm.ui.tools_dialogs import GrabberDialog
    gd = GrabberDialog(ctl, url="https://example.com/downloads/")
    gd.show()
    shot(gd, "grabber")

    # empty state
    w.sidebar.setCurrentRow(w.sidebar.count() - 1)
    w.proxy.set_mode("category", "Images")
    w._update_empty()
    shot(w, "empty")
    ctl.quitting = True
    app.quit()


QTimer.singleShot(300, run)
app.exec()
print("saved to", OUT)
