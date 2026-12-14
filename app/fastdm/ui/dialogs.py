"""Dialogs: add URL, download info, video quality, progress, complete, batch, links, properties…"""
from __future__ import annotations

import os
import re
from urllib.parse import urlparse

import requests
from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QTabWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .. import media
from .. import models as M
from ..config import CATEGORY_ORDER, category_for, file_ext
from ..engine import probe
from ..models import DownloadItem
from ..netutil import human_size, human_speed, human_time, make_session, request_auth, request_headers, sanitize_filename
from ..i18n import tr
from . import icons, theme
from .base import BaseDialog
from .bg import run_bg
from .widgets import Card, SegmentBar, StatBlock, button, hline, label, open_file, open_folder

URL_RE = re.compile(r"^(https?|ftp)://[^\s/$.?#][^\s]*$", re.I)


def looks_like_url(text: str) -> bool:
    return bool(URL_RE.match((text or "").strip()))


def category_combo(current="Other"):
    cb = QComboBox()
    for cat in CATEGORY_ORDER:
        cb.addItem(icons.icon(theme.CATEGORY_ICONS[cat], theme.CATEGORY_COLORS[cat]), cat)
    cb.setCurrentText(current)
    return cb


class FolderPicker(QWidget):
    changed = Signal(str)

    def __init__(self, path=""):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.edit = QLineEdit(path)
        self.edit.textEdited.connect(self.changed)
        b = button("", "mdi6.folder-open-outline", tip="Choose folder", slot=self.browse)
        b.setFixedWidth(40)
        lay.addWidget(self.edit, 1)
        lay.addWidget(b)
        self.user_changed = False

    def browse(self):
        d = QFileDialog.getExistingDirectory(self, "Choose folder", self.edit.text() or os.path.expanduser("~"))
        if d:
            self.edit.setText(os.path.normpath(d))
            self.user_changed = True
            self.changed.emit(d)

    def path(self):
        return self.edit.text().strip()

    def set_path(self, p):
        self.edit.setText(p)


def queue_menu(parent, manager, callback):
    menu = QMenu(parent)
    for q in manager.queues:
        menu.addAction(icons.icon("mdi6.tray-full"), q["name"], lambda qid=q["id"]: callback(qid))
    return menu


# ------------------------------------------------------------------ add url
class AddUrlDialog(BaseDialog):
    def __init__(self, parent, url=""):
        super().__init__(parent, "Add new download", "mdi6.link-variant", "Paste the address of the file or video page.", 560)
        self.url = QLineEdit(url)
        self.url.setPlaceholderText("https://example.com/file.zip")
        self.url.setMinimumHeight(36)
        self.body.addWidget(self.url)
        self.auth = QCheckBox("This site needs a username and password")
        self.body.addWidget(self.auth)
        self.auth_box = QWidget()
        f = QFormLayout(self.auth_box)
        f.setContentsMargins(26, 0, 0, 0)
        self.user = QLineEdit()
        self.pw = QLineEdit()
        self.pw.setEchoMode(QLineEdit.Password)
        f.addRow("Username", self.user)
        f.addRow("Password", self.pw)
        self.auth_box.setVisible(False)
        self.auth.toggled.connect(self.auth_box.setVisible)
        self.body.addWidget(self.auth_box)
        self.buttons.addStretch()
        self.buttons.addWidget(button("Cancel", slot=self.reject))
        self.ok = button("Continue", "mdi6.arrow-right", "Primary", slot=self.accept)
        self.ok.setDefault(True)
        self.buttons.addWidget(self.ok)
        self.url.textChanged.connect(lambda t: self.ok.setEnabled(looks_like_url(t)))
        self.ok.setEnabled(looks_like_url(url))
        if not url:
            clip = QGuiApplication.clipboard().text().strip()
            if looks_like_url(clip):
                self.url.setText(clip)
        self.url.selectAll()


# ------------------------------------------------------------- download info
class DownloadInfoDialog(BaseDialog):
    """IDM's "Download File Info" window."""

    def __init__(self, ctl, item: DownloadItem, parent=None):
        super().__init__(parent, "Download file info", None, "", 600)
        self.ctl = ctl
        self.item = item
        self.result_action = None
        self.result_queue = ""
        s = ctl.settings
        self.title_label.setText("Download file info")

        top = Card(horizontal=True, spacing=14)
        self.badge = QLabel()
        self.badge.setFixedSize(48, 48)
        top.lay.addWidget(self.badge, 0, Qt.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(6)
        self.name = QLineEdit(item.filename)
        self.name.setPlaceholderText("Getting file name…")
        self.name.setStyleSheet("font-size: 11pt; font-weight: 600;")
        self.name.textEdited.connect(self._name_edited)
        col.addWidget(self.name)
        pills = QHBoxLayout()
        pills.setSpacing(6)
        self.size_pill = label("Checking size…", "Pill")
        self.resume_pill = label("", "Pill")
        self.resume_pill.hide()
        self.host_pill = label(urlparse(item.url).hostname or "", "Pill")
        for w in (self.size_pill, self.resume_pill, self.host_pill):
            pills.addWidget(w)
        pills.addStretch()
        col.addLayout(pills)
        top.lay.addLayout(col, 1)
        self.body.addWidget(top)

        form = QFormLayout()
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(10)
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.url = QLineEdit(item.url)
        self.url.setReadOnly(True)
        self.url.setCursorPosition(0)
        form.addRow(label("Address", "Muted"), self.url)
        self.cat = category_combo(item.category if item.category != "Other" else category_for(item.filename or item.url.split("?")[0]))
        self.cat.currentTextChanged.connect(self._cat_changed)
        form.addRow(label("Category", "Muted"), self.cat)
        self.folder = FolderPicker(item.folder or s.folder_for_category(self.cat.currentText()))
        form.addRow(label("Save to", "Muted"), self.folder)
        self.desc = QLineEdit(item.description)
        self.desc.setPlaceholderText("Optional note")
        form.addRow(label("Description", "Muted"), self.desc)
        self.body.addLayout(form)

        self.remember = QCheckBox("Remember this folder for the category")
        self.body.addWidget(self.remember)
        self.err = label("", "Error", wrap=True)
        self.err.hide()
        self.body.addWidget(self.err)

        later = button("Download later", "mdi6.clock-outline")
        later.setMenu(queue_menu(self, ctl.manager, self._later))
        self.buttons.addWidget(later)
        self.zip_btn = button("Preview ZIP", "mdi6.zip-box-outline", slot=self._zip)
        self.zip_btn.hide()
        self.buttons.addWidget(self.zip_btn)
        self.buttons.addStretch()
        self.buttons.addWidget(button("Cancel", slot=self.reject))
        self.start_btn = button("Start download", "mdi6.download", "Primary", slot=self._now)
        self.start_btn.setDefault(True)
        self.buttons.addWidget(self.start_btn)

        self._name_user = bool(item.filename)
        if item.size and item.size > 0:  # the browser already told us: no need to wait for the check
            self.size_pill.setText(human_size(item.size))
        self._update_badge()
        run_bg(self._probe, self._probed)

    def _probe(self):
        s = self.ctl.settings
        sess = make_session(s, self.item)
        try:
            return probe(sess, self.item.url, request_headers(s, self.item), request_auth(s, self.item), 20)
        finally:
            sess.close()

    def _probed(self, res, err):
        if not self.isVisible() and self.result_action is not None:
            return
        if err:
            self.size_pill.setText("Size unknown")
            self.err.setText(f"Could not check the file: {err}")
            self.err.show()
            if not self.name.text():
                self.name.setText(sanitize_filename(os.path.basename(urlparse(self.item.url).path) or "download"))
            return
        self.item.size = res.size
        self.size_pill.setText(human_size(res.size) if res.size > 0 else "Size unknown")
        self.resume_pill.setText("Resume supported" if res.resumable else "No resume")
        self.resume_pill.setStyleSheet(f"color: {theme.c('success') if res.resumable else theme.c('warning')};")
        self.resume_pill.show()
        if not self._name_user and res.filename:
            self.name.setText(res.filename)
            self._auto_category()
        self._resumable = res.resumable
        self.zip_btn.setVisible(res.resumable and res.size > 0 and self.name.text().lower().endswith(".zip"))
        if res.content_type == "text/html":
            self.err.setText("This address returned a web page, not a file. If it is a video page, use the browser "
                             "extension's video button instead.")
            self.err.show()

    def _zip(self):
        self._apply()
        self.ctl.zip_preview(self.item, self.item.size)

    def _name_edited(self, _):
        self._name_user = True
        self._auto_category()

    def _auto_category(self):
        cat = category_for(self.name.text())
        if cat != "Other" or file_ext(self.name.text()):
            self.cat.setCurrentText(cat)
        self._update_badge()

    def _cat_changed(self, cat):
        if not self.folder.user_changed:
            self.folder.set_path(self.ctl.settings.folder_for_category(cat))
        self._update_badge()

    def _update_badge(self):
        self.badge.setPixmap(icons.file_badge(self.cat.currentText(), 48))

    def _apply(self):
        it = self.item
        it.filename = sanitize_filename(self.name.text().strip()) if self.name.text().strip() else ""
        it.category = self.cat.currentText()
        it.folder = self.folder.path() or self.ctl.settings.folder_for_category(it.category)
        it.description = self.desc.text().strip()
        if self.remember.isChecked():
            dirs = dict(self.ctl.settings.get("category_dirs") or {})
            dirs[it.category] = it.folder
            self.ctl.settings.set("category_dirs", dirs)
            self.ctl.settings.save()

    def _now(self):
        self._apply()
        self.result_action = "now"
        self.accept()

    def _later(self, qid):
        self._apply()
        self.result_action = "later"
        self.result_queue = qid
        self.accept()


# ---------------------------------------------------------------- media
class MediaDialog(BaseDialog):
    """Choose quality for YouTube & other video pages / streams."""

    def __init__(self, ctl, item: DownloadItem, parent=None):
        super().__init__(parent, "Download video", "mdi6.youtube", "Fetching video information…", 640, "danger")
        self.ctl = ctl
        self.item = item
        self.info = None
        self.result_action = None
        self.result_queue = ""

        card = Card(horizontal=True, spacing=14)
        self.thumb = QLabel()
        self.thumb.setFixedSize(176, 99)
        self.thumb.setAlignment(Qt.AlignCenter)
        self.thumb.setStyleSheet(f"background:{theme.c('surface3')}; border-radius:8px;")
        self.thumb.setPixmap(icons.icon("mdi6.movie-open-outline", theme.c("faint")).pixmap(40, 40))
        card.lay.addWidget(self.thumb)
        info = QVBoxLayout()
        info.setSpacing(4)
        self.vtitle = label("Loading…", "H3", wrap=True)
        self.vmeta = label(urlparse(item.url).hostname or "", "Muted")
        info.addWidget(self.vtitle)
        info.addWidget(self.vmeta)
        info.addStretch()
        card.lay.addLayout(info, 1)
        self.body.addWidget(card)

        self.body.addWidget(label("Quality", "H3"))
        self.qlist = QListWidget()
        self.qlist.setMinimumHeight(200)
        self.qlist.setSpacing(1)
        self.body.addWidget(self.qlist)
        self.loading = label("Getting available qualities… (the first time QDM installs its video tools, this can take a minute)", "Muted", wrap=True)
        self.body.addWidget(self.loading)

        opts = QHBoxLayout()
        self.playlist = QCheckBox("Download the whole playlist")
        self.playlist.setVisible("list=" in item.url or "/playlist" in item.url)
        self.subs = QCheckBox("Subtitles (English/Bangla)")
        opts.addWidget(self.playlist)
        opts.addWidget(self.subs)
        opts.addStretch()
        self.body.addLayout(opts)
        form = QFormLayout()
        form.setHorizontalSpacing(14)
        self.name = QLineEdit()
        self.name.setPlaceholderText("File name")
        form.addRow(label("File name", "Muted"), self.name)
        self.folder = FolderPicker(item.folder or ctl.settings.folder_for_category("Video"))
        form.addRow(label("Save to", "Muted"), self.folder)
        self.body.addLayout(form)
        self.err = label("", "Error", wrap=True)
        self.err.hide()
        self.body.addWidget(self.err)

        later = button("Download later", "mdi6.clock-outline")
        later.setMenu(queue_menu(self, ctl.manager, self._later))
        self.buttons.addWidget(later)
        self.retry = button("Retry", "mdi6.refresh", slot=self._load)
        self.retry.hide()
        self.buttons.addWidget(self.retry)
        self.buttons.addStretch()
        self.buttons.addWidget(button("Cancel", slot=self.reject))
        self.start_btn = button("Download", "mdi6.download", "Primary", slot=self._now)
        self.buttons.addWidget(self.start_btn)
        self.qlist.currentRowChanged.connect(self._quality_changed)
        self._user_picked = False
        # show the usual qualities straight away; real sizes replace them when yt-dlp answers
        self._fill(self._standard_options())
        self._load()

    def _load(self):
        self.err.hide()
        self.retry.hide()
        self.loading.show()
        self.start_btn.setEnabled(True)
        run_bg(media.fetch_info, self._loaded, self.item, self.ctl.settings)

    def _loaded(self, info, err):
        self.loading.hide()
        if err:
            self.subtitle_label.setText("Could not read this video page.")
            self.err.setText(str(err))
            self.err.show()
            self.retry.show()
            self.vtitle.setText(self.item.media_title or self.item.page_url or self.item.url)
            # still let the user pick an exact quality (yt-dlp picks the closest one)
            opts = self._standard_options()
            alt = self._alt_options()
            if alt:
                self.subtitle_label.setText("Could not read this page – you can still save what the browser is playing.")
            self._fill(alt + opts if alt else opts)
            if alt:
                self.qlist.setCurrentRow(0)
            return
        self.info = info
        self.subtitle_label.setText("Choose the quality you want.")
        self.vtitle.setText(info["title"])
        meta = []
        if info.get("uploader"):
            meta.append(info["uploader"])
        if info.get("duration"):
            meta.append(human_time(info["duration"]))
        if info.get("extractor"):
            meta.append(info["extractor"])
        self.vmeta.setText("  •  ".join(meta))
        if info.get("is_playlist"):
            self.playlist.setVisible(True)
            self.playlist.setChecked(True)
            self.playlist.setText(f"Download the whole playlist ({info.get('entries', 0)} videos)")
        self.subs.setEnabled(True)
        keep = self._key()
        self._fill(info["options"] + self._alt_options(), keep=keep if self._user_picked else None)
        if info.get("thumbnail"):
            run_bg(lambda u: requests.get(u, timeout=15).content, self._thumb, info["thumbnail"])

    @staticmethod
    def _standard_options():
        opts = [{"key": "best", "label": "Best quality (auto)", "size": 0}]
        for h, tag in ((2160, " 4K"), (1440, " 2K"), (1080, " HD"), (720, " HD"), (480, ""), (360, ""), (240, ""), (144, "")):
            opts.append({"key": f"h{h}", "label": f"{h}p{tag}  (if available)", "size": 0})
        opts += [{"key": "mp3", "label": "Audio only – MP3", "size": 0},
                 {"key": "m4a", "label": "Audio only – M4A (original)", "size": 0}]
        return opts

    def _alt_options(self):
        """Streams the extension saw the browser play (stories, players yt-dlp can't read)."""
        out = []
        for i, a in enumerate(self.item.media_alt or []):
            kind = "Audio" if a.get("type") == "audio" else "Video"
            ext = media.alt_ext(a)
            size = int(a.get("size") or 0)
            out.append({"key": f"alt:{i}", "label": f"{kind} from browser player  ({ext.upper()})", "size": size})
        return out

    def _thumb(self, data, err):
        if err or not data:
            return
        pm = QPixmap()
        if pm.loadFromData(data):
            self.thumb.setPixmap(pm.scaled(176, 99, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation).copy(0, 0, 176, 99))

    def _fill(self, options, keep=None):
        self._filling = True
        self.qlist.clear()
        default = keep or self.ctl.settings.get("video_default_quality") or "best"
        sel = 0
        for i, o in enumerate(options):
            ic = "mdi6.web" if o["key"].startswith("alt:") else "mdi6.music-note" if o["key"] in ("mp3", "m4a") else ("mdi6.star-four-points-outline" if o["key"] == "best" else "mdi6.video-outline")
            text = tr(o["label"]) + (f"      ~{human_size(o['size'])}" if o.get("size") else "")
            li = QListWidgetItem(icons.icon(ic, theme.c("muted")), text)
            li.setData(Qt.UserRole, o["key"])
            li.setSizeHint(QSize(0, 36))
            self.qlist.addItem(li)
            if o["key"] == default:
                sel = i
        if keep and options and options[sel]["key"] != keep and keep.startswith("h") and keep[1:].isdigit():
            # that exact quality is not there: take the closest lower one
            want = int(keep[1:])
            hs = [(int(o["key"][1:]), i) for i, o in enumerate(options)
                  if o["key"].startswith("h") and o["key"][1:].isdigit() and int(o["key"][1:]) <= want]
            if hs:
                sel = max(hs)[1]
        self.qlist.setCurrentRow(sel)
        self._filling = False

    def _quality_changed(self, row):
        if not getattr(self, "_filling", False):
            self._user_picked = True
        key = self._key()
        if not self.name.isModified():
            title = (self.info or {}).get("title") or self.item.media_title or "video"
            self.name.setText(media.suggested_media_name({"title": title}, key))
        if not self.folder.user_changed:
            self.folder.set_path(self.ctl.settings.folder_for_category("Music" if key in ("mp3", "m4a") else "Video"))

    def _key(self):
        li = self.qlist.currentItem()
        return li.data(Qt.UserRole) if li else "best"

    def _apply(self):
        it = self.item
        key = self._key()
        if key.startswith("alt:"):
            a = it.media_alt[int(key[4:])]
            title = (self.info or {}).get("title") or it.media_title or "video"
            it.kind = M.KIND_HTTP
            it.page_url = it.page_url or it.url
            it.referer = it.referer or it.page_url
            it.url = a["url"]
            it.media_format = it.media_audio_only = ""
            it.media_playlist = False
            it.media_title = title
            ext = media.alt_ext(a)
            name = self.name.text().strip() or title
            it.filename = sanitize_filename(os.path.splitext(name)[0] + "." + ext)
            it.size = int(a.get("size") or 0) or -1
            it.category = "Music" if a.get("type") == "audio" else "Video"
            it.folder = self.folder.path() or self.ctl.settings.folder_for_category(it.category)
            return
        it.kind = M.KIND_MEDIA
        it.media_audio_only = key if key in ("mp3", "m4a") else ""
        it.media_format = "" if key in ("mp3", "m4a") else key
        it.media_playlist = self.playlist.isVisible() and self.playlist.isChecked()
        it.media_subs = self.subs.isChecked()
        it.media_title = (self.info or {}).get("title") or it.media_title
        it.media_thumb = (self.info or {}).get("thumbnail") or ""
        it.filename = sanitize_filename(self.name.text()) if self.name.text().strip() else ""
        if it.media_playlist:
            it.filename = sanitize_filename(it.media_title or "Playlist")
        it.category = "Music" if it.media_audio_only else "Video"
        it.folder = self.folder.path() or self.ctl.settings.folder_for_category(it.category)

    def _now(self):
        self._apply()
        self.result_action = "now"
        self.accept()

    def _later(self, qid):
        self._apply()
        self.result_action = "later"
        self.result_queue = qid
        self.accept()


# -------------------------------------------------------------- progress
class ProgressDialog(BaseDialog):
    """Live progress window with per-connection details (IDM style)."""

    def __init__(self, ctl, item: DownloadItem, parent=None):
        super().__init__(None, "Downloading", None, "", 620)
        self.setWindowFlag(Qt.WindowMinimizeButtonHint, True)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.ctl = ctl
        self.item = item
        head = Card(horizontal=True, spacing=14)
        self.badge = QLabel()
        self.badge.setPixmap(icons.file_badge(item.category, 44, item.kind))
        head.lay.addWidget(self.badge, 0, Qt.AlignTop)
        tl = QVBoxLayout()
        tl.setSpacing(3)
        self.fname = label(item.filename or item.media_title or "…", "H3")
        self.furl = label("", "Faint")
        self.furl.setText(self.furl.fontMetrics().elidedText(item.url, Qt.ElideMiddle, 460))
        self.furl.setToolTip(item.url)
        tl.addWidget(self.fname)
        tl.addWidget(self.furl)
        head.lay.addLayout(tl, 1)
        self.pct = label("0%", "Big")
        head.lay.addWidget(self.pct, 0, Qt.AlignVCenter)
        self.body.addWidget(head)

        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setFixedHeight(10)
        self.body.addWidget(self.bar)

        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(12)
        self.st_status = StatBlock("Status")
        self.st_size = StatBlock("File size")
        self.st_done = StatBlock("Downloaded")
        self.st_speed = StatBlock("Transfer rate")
        self.st_eta = StatBlock("Time left")
        self.st_resume = StatBlock("Resume capability")
        for i, w in enumerate([self.st_status, self.st_size, self.st_done, self.st_speed, self.st_eta, self.st_resume]):
            grid.addWidget(w, i // 3, i % 3)
        self.body.addLayout(grid)

        self.details = QWidget()
        dl = QVBoxLayout(self.details)
        dl.setContentsMargins(0, 0, 0, 0)
        dl.setSpacing(8)
        dl.addWidget(label("Connections", "H3"))
        self.segbar = SegmentBar()
        dl.addWidget(self.segbar)
        self.conns = QTreeWidget()
        self.conns.setColumnCount(3)
        self.conns.setHeaderLabels(["#", "Downloaded", "Info"])
        self.conns.setRootIsDecorated(False)
        self.conns.setMinimumHeight(150)
        self.conns.header().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.conns.header().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.conns.header().setStretchLastSection(True)
        self.conns.setSelectionMode(QAbstractItemView.NoSelection)
        dl.addWidget(self.conns)
        self.body.addWidget(self.details)

        opts = QHBoxLayout()
        self.limit = QCheckBox("Limit speed to")
        self.limit_val = QSpinBox()
        self.limit_val.setRange(10, 1_000_000)
        self.limit_val.setSuffix(" KB/s")
        self.limit_val.setValue(item.speed_limit_kbps or 500)
        self.limit.setChecked(bool(item.speed_limit_kbps))
        self.limit.toggled.connect(self._limit_changed)
        self.limit_val.valueChanged.connect(self._limit_changed)
        opts.addWidget(self.limit)
        opts.addWidget(self.limit_val)
        opts.addStretch()
        self.when_done = QComboBox()
        self.when_done.addItems(["When done: show dialog", "When done: open file", "When done: do nothing",
                                 "When done: shut down PC"])
        opts.addWidget(self.when_done)
        self.body.addLayout(opts)

        self.toggle_details = button("Hide details", "mdi6.chevron-up", "Flat", slot=self._toggle)
        self.buttons.addWidget(self.toggle_details)
        self.buttons.addStretch()
        self.cancel_btn = button("Cancel", "mdi6.close", slot=self._cancel)
        self.buttons.addWidget(self.cancel_btn)
        self.pause_btn = button("Pause", "mdi6.pause", "Primary", slot=self._pause)
        self.buttons.addWidget(self.pause_btn)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(400)
        self.refresh()

    def _toggle(self):
        vis = not self.details.isVisible()
        self.details.setVisible(vis)
        self.toggle_details.setText("Hide details" if vis else "Show details")
        self.toggle_details.setIcon(icons.icon("mdi6.chevron-up" if vis else "mdi6.chevron-down"))
        QTimer.singleShot(0, self.adjustSize)

    def _limit_changed(self, *_):
        kb = self.limit_val.value() if self.limit.isChecked() else 0
        self.item.speed_limit_kbps = kb
        d = self.ctl.manager.downloader(self.item)
        if d:
            d.set_item_limit(kb)
        self.ctl.manager.mark_dirty()

    def _pause(self):
        m = self.ctl.manager
        if m.is_running(self.item):
            m.pause(self.item)
        elif self.item.status != M.COMPLETED:
            m.start(self.item)

    def _cancel(self):
        if self.ctl.manager.is_running(self.item):
            self.ctl.manager.pause(self.item)
        self.close()

    def refresh(self):
        it = self.item
        if it not in self.ctl.manager.items:
            self.close()
            return
        prog = it.progress
        running = self.ctl.manager.is_running(it)
        self.pct.setText(f"{int(prog * 100)}%" if it.size > 0 or it.status == M.COMPLETED else "…")
        self.setWindowTitle(f"{int(prog * 100)}% {it.filename or it.media_title} – QDM")
        self.fname.setText(it.filename or it.media_title or "…")
        if it.size <= 0 and running:
            self.bar.setRange(0, 0)
        else:
            self.bar.setRange(0, 1000)
            self.bar.setValue(int(prog * 1000))
        status = M.STATUS_LABELS.get(it.status, it.status)
        if it.message and it.status != M.COMPLETED:
            status = it.message if it.status in (M.CONNECTING, M.MERGING, M.ERROR) else status
        if it.status == M.ERROR:
            status = it.error or "Error"
        self.st_status.set(status)
        self.st_status.v.setStyleSheet(f"color: {theme.c('danger')};" if it.status == M.ERROR else "")
        self.st_size.set(human_size(it.size) if it.size > 0 else "Unknown")
        self.st_done.set(f"{human_size(it.downloaded, '0 B')}" + (f"  ({prog * 100:.1f}%)" if it.size > 0 else ""))
        self.st_speed.set(human_speed(it.speed) or "—")
        self.st_eta.set(human_time(it.eta) or "—")
        self.st_resume.set("Yes" if it.resumable or it.kind == M.KIND_MEDIA else ("No" if it.size > 0 else "—"))
        self.pause_btn.setText("Pause" if running else "Resume")
        self.pause_btn.setIcon(icons.icon("mdi6.pause" if running else "mdi6.play", "#ffffff"))
        self.pause_btn.setEnabled(it.status != M.COMPLETED)
        d = self.ctl.manager.downloader(it)
        workers = getattr(d, "workers", []) if d else []
        segs = [(s.start, s.end, s.pos) for s in it.segments]
        active = {w["seg"].start for w in workers if w.get("seg") is not None and w["status"] == "Receiving data"}
        self.segbar.set_data(it.size, segs, prog, active)
        if self.conns.topLevelItemCount() != len(workers):
            self.conns.clear()
            for w in workers:
                self.conns.addTopLevelItem(QTreeWidgetItem([str(w["n"]), "", ""]))
        for i, w in enumerate(workers):
            row = self.conns.topLevelItem(i)
            if row:
                row.setText(1, human_size(w["done"], "0 B"))
                st = w["status"]
                if st == "Receiving data" and w.get("seg") is not None:
                    st = f"Receiving data  ({human_size(w['seg'].remaining)} left in part)"
                row.setText(2, st)
        if it.status == M.COMPLETED:
            choice = self.when_done.currentIndex()
            self.timer.stop()
            self.close()
            self.ctl.on_progress_dialog_done(it, choice)

    def closeEvent(self, e):
        self.timer.stop()
        self.ctl.progress_dialogs.pop(self.item.id, None)
        super().closeEvent(e)


# -------------------------------------------------------------- complete
class CompleteDialog(BaseDialog):
    def __init__(self, ctl, item: DownloadItem, parent=None):
        super().__init__(None, "Download complete", "mdi6.check-circle", "", 520, "success")
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.ctl = ctl
        self.item = item
        card = Card(horizontal=True, spacing=14)
        b = QLabel()
        b.setPixmap(icons.file_badge(item.category, 44, item.kind))
        card.lay.addWidget(b, 0, Qt.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(3)
        col.addWidget(label(item.filename, "H3", wrap=True))
        col.addWidget(label(f"{human_size(item.size)}  •  {os.path.dirname(item.filepath) or item.folder}", "Muted", wrap=True))
        if item.message:
            col.addWidget(label(item.message, "Error" if item.error else "Muted", wrap=True))
        card.lay.addLayout(col, 1)
        self.body.addWidget(card)
        self.dont = QCheckBox("Don't show this dialog again")
        self.body.addWidget(self.dont)
        self.buttons.addWidget(button("Open folder", "mdi6.folder-open-outline", slot=self._folder))
        self.buttons.addStretch()
        self.buttons.addWidget(button("Close", slot=self.close))
        ob = button("Open", "mdi6.open-in-new", "Primary", slot=self._open)
        ob.setDefault(True)
        self.buttons.addWidget(ob)

    def _open(self):
        open_file(self.item.filepath)
        self.close()

    def _folder(self):
        open_folder(self.item.filepath or self.item.folder)
        self.close()

    def closeEvent(self, e):
        if self.dont.isChecked():
            self.ctl.settings.set("done_notice", "off")
            self.ctl.settings.save()
        super().closeEvent(e)


# ----------------------------------------------------------------- batch
def expand_pattern(pattern: str, start, end, width: int) -> list[str]:
    """IDM batch: address with a * wildcard and a numeric/letter range."""
    out = []
    if "*" not in pattern:
        return [pattern]
    if isinstance(start, str) and not start.isdigit():
        a, b = ord(start), ord(end)
        step = 1 if b >= a else -1
        for o in range(a, b + step, step):
            out.append(pattern.replace("*", chr(o)))
    else:
        a, b = int(start), int(end)
        step = 1 if b >= a else -1
        for n in range(a, b + step, step):
            out.append(pattern.replace("*", str(n).zfill(width)))
    return out


class BatchDialog(BaseDialog):
    def __init__(self, ctl, parent=None, text=""):
        super().__init__(parent, "Batch download", "mdi6.playlist-plus",
                         "Download many files at once – paste links, or use a numbered pattern.", 640)
        self.ctl = ctl
        self.result_urls = []
        self.result_action = None
        self.result_queue = ""
        tabs = QTabWidget()
        # paste tab
        w1 = QWidget()
        l1 = QVBoxLayout(w1)
        l1.setContentsMargins(12, 12, 12, 12)
        self.paste = QPlainTextEdit(text)
        self.paste.setPlaceholderText("One link per line…")
        l1.addWidget(self.paste)
        tabs.addTab(w1, "Paste links")
        # pattern tab
        w2 = QWidget()
        l2 = QFormLayout(w2)
        l2.setContentsMargins(12, 12, 12, 12)
        l2.setVerticalSpacing(10)
        self.pattern = QLineEdit()
        self.pattern.setPlaceholderText("https://example.com/files/part*.zip")
        l2.addRow("Address with *", self.pattern)
        rng = QHBoxLayout()
        self.p_from = QLineEdit("1")
        self.p_to = QLineEdit("10")
        self.p_width = QSpinBox()
        self.p_width.setRange(1, 6)
        self.p_width.setPrefix("Digits: ")
        for wdg in (self.p_from, self.p_to):
            wdg.setMaximumWidth(80)
        rng.addWidget(QLabel("From"))
        rng.addWidget(self.p_from)
        rng.addWidget(QLabel("to"))
        rng.addWidget(self.p_to)
        rng.addWidget(self.p_width)
        rng.addStretch()
        l2.addRow("Range", rng)
        self.example = label("", "Muted")
        l2.addRow("", self.example)
        tabs.addTab(w2, "Pattern")
        for wdg in (self.pattern, self.p_from, self.p_to):
            wdg.textChanged.connect(self._preview)
        self.p_width.valueChanged.connect(self._preview)
        self.tabs = tabs
        self.body.addWidget(tabs)
        form = QFormLayout()
        self.folder = FolderPicker(ctl.settings.get("download_dir"))
        self.use_cats = QCheckBox("Sort into category folders")
        self.use_cats.setChecked(bool(ctl.settings.get("category_subfolders")))
        form.addRow(label("Save to", "Muted"), self.folder)
        form.addRow("", self.use_cats)
        self.body.addLayout(form)
        later = button("Add to queue", "mdi6.tray-full")
        later.setMenu(queue_menu(self, ctl.manager, self._later))
        self.buttons.addWidget(later)
        self.buttons.addStretch()
        self.buttons.addWidget(button("Cancel", slot=self.reject))
        self.buttons.addWidget(button("Download all", "mdi6.download", "Primary", slot=self._now))

    def _preview(self):
        urls = self._pattern_urls()
        if urls:
            self.example.setText(f"{len(urls)} files: {urls[0]}  …  {urls[-1]}" if len(urls) > 1 else urls[0])
        else:
            self.example.setText("")

    def _pattern_urls(self):
        pat = self.pattern.text().strip()
        if "*" not in pat:
            return []
        a, b = self.p_from.text().strip(), self.p_to.text().strip()
        try:
            if a.isdigit() and b.isdigit():
                return expand_pattern(pat, int(a), int(b), self.p_width.value())[:5000]
            if len(a) == 1 and len(b) == 1:
                return expand_pattern(pat, a, b, 1)
        except Exception:
            pass
        return []

    def urls(self):
        if self.tabs.currentIndex() == 1:
            return self._pattern_urls()
        found = re.findall(r"(?:https?|ftp)://[^\s<>\"']+", self.paste.toPlainText())
        seen, out = set(), []
        for u in found:
            if u not in seen:
                seen.add(u)
                out.append(u)
        return out

    def _now(self):
        self.result_urls = self.urls()
        self.result_action = "now"
        if self.result_urls:
            self.accept()

    def _later(self, qid):
        self.result_urls = self.urls()
        self.result_action = "later"
        self.result_queue = qid
        if self.result_urls:
            self.accept()


# ----------------------------------------------------------------- links
LINK_TYPES = {
    "Video": ["Video"],
    "Music": ["Music"],
    "Archives": ["Compressed"],
    "Documents": ["Documents"],
    "Programs": ["Programs"],
    "Images": ["Images"],
    "Other": ["Other"],
}


class LinksDialog(BaseDialog):
    """Pick files from a list of links (e.g. 'Download all links' from the browser)."""

    def __init__(self, ctl, links: list[dict], parent=None, title="Download links"):
        super().__init__(parent, title, "mdi6.link-variant", f"{len(links)} links found on the page.", 760)
        self.ctl = ctl
        self.links = links
        self.result_action = None
        self.result_queue = ""
        bar = QHBoxLayout()
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Filter, e.g. .mp4  or  part")
        self.filter.textChanged.connect(self._apply_filter)
        bar.addWidget(self.filter, 1)
        self.type_boxes = {}
        for t in LINK_TYPES:
            cb = QCheckBox(t)
            cb.setChecked(t != "Other")
            cb.toggled.connect(self._apply_filter)
            self.type_boxes[t] = cb
            bar.addWidget(cb)
        self.body.addLayout(bar)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["File", "Type", "Address"])
        self.tree.setRootIsDecorated(False)
        self.tree.setMinimumHeight(320)
        self.tree.header().setSectionResizeMode(0, QHeaderView.Interactive)
        self.tree.setColumnWidth(0, 280)
        self.tree.setColumnWidth(1, 90)
        for ln in links:
            url = ln.get("url", "")
            name = os.path.basename(urlparse(url).path) or ln.get("text") or url
            if ln.get("text") and ln.get("text") != "media":
                name_tip = ln["text"]
            else:
                name_tip = url
            cat = category_for(urlparse(url).path)
            row = QTreeWidgetItem([name, cat, url])
            row.setIcon(0, icons.icon(theme.CATEGORY_ICONS[cat], theme.CATEGORY_COLORS[cat]))
            row.setData(0, Qt.UserRole, ln)
            row.setToolTip(0, name_tip)
            row.setFlags(row.flags() | Qt.ItemIsUserCheckable)
            row.setCheckState(0, Qt.Unchecked if cat == "Other" else Qt.Checked)
            self.tree.addTopLevelItem(row)
        self.body.addWidget(self.tree)
        sel = QHBoxLayout()
        sel.addWidget(button("Select all", obj="Link", slot=lambda: self._check_all(True)))
        sel.addWidget(button("Select none", obj="Link", slot=lambda: self._check_all(False)))
        self.count = label("", "Muted")
        sel.addStretch()
        sel.addWidget(self.count)
        self.body.addLayout(sel)
        form = QFormLayout()
        self.folder = FolderPicker(ctl.settings.get("download_dir"))
        form.addRow(label("Save to", "Muted"), self.folder)
        self.body.addLayout(form)
        later = button("Add to queue", "mdi6.tray-full")
        later.setMenu(queue_menu(self, ctl.manager, self._later))
        self.buttons.addWidget(later)
        self.buttons.addStretch()
        self.buttons.addWidget(button("Cancel", slot=self.reject))
        self.buttons.addWidget(button("Download selected", "mdi6.download", "Primary", slot=self._now))
        self.tree.itemChanged.connect(lambda *_: self._count())
        self._apply_filter()

    def _apply_filter(self):
        text = self.filter.text().lower().strip()
        cats = {c for t, cb in self.type_boxes.items() if cb.isChecked() for c in LINK_TYPES[t]}
        for i in range(self.tree.topLevelItemCount()):
            row = self.tree.topLevelItem(i)
            ok = row.text(1) in cats and (not text or text in (row.text(0) + row.text(2)).lower())
            row.setHidden(not ok)
        self._count()

    def _check_all(self, on):
        for i in range(self.tree.topLevelItemCount()):
            row = self.tree.topLevelItem(i)
            if not row.isHidden():
                row.setCheckState(0, Qt.Checked if on else Qt.Unchecked)

    def selected(self):
        out = []
        for i in range(self.tree.topLevelItemCount()):
            row = self.tree.topLevelItem(i)
            if not row.isHidden() and row.checkState(0) == Qt.Checked:
                out.append(row.data(0, Qt.UserRole))
        return out

    def _count(self):
        self.count.setText(f"{len(self.selected())} selected")

    def _now(self):
        self.result_action = "now"
        self.accept()

    def _later(self, qid):
        self.result_action = "later"
        self.result_queue = qid
        self.accept()


# ------------------------------------------------------------ properties
class PropertiesDialog(BaseDialog):
    def __init__(self, ctl, item: DownloadItem, parent=None):
        super().__init__(parent, "Properties", "mdi6.information-outline", item.filename, 620)
        self.ctl = ctl
        self.item = item
        form = QFormLayout()
        form.setVerticalSpacing(10)
        form.setHorizontalSpacing(14)
        self.name = QLineEdit(item.filename)
        self.url = QLineEdit(item.url)
        self.url.setCursorPosition(0)
        self.ref = QLineEdit(item.referer)
        self.folder = FolderPicker(item.folder)
        self.desc = QLineEdit(item.description)
        self.user = QLineEdit(item.auth_user)
        self.pw = QLineEdit(item.auth_pass)
        self.pw.setEchoMode(QLineEdit.Password)
        self.conn = QSpinBox()
        self.conn.setRange(0, 32)
        self.conn.setSpecialValueText("Default")
        self.conn.setValue(item.connections)
        form.addRow(label("File name", "Muted"), self.name)
        form.addRow(label("Address", "Muted"), self.url)
        form.addRow(label("Referer", "Muted"), self.ref)
        form.addRow(label("Folder", "Muted"), self.folder)
        form.addRow(label("Description", "Muted"), self.desc)
        form.addRow(label("Username", "Muted"), self.user)
        form.addRow(label("Password", "Muted"), self.pw)
        form.addRow(label("Connections", "Muted"), self.conn)
        self.body.addLayout(form)
        info = []
        info.append(f"Status: {M.STATUS_LABELS.get(item.status, item.status)}")
        info.append(f"Size: {human_size(item.size)}  •  Downloaded: {human_size(item.downloaded, '0 B')}")
        if item.filepath:
            info.append(f"Saved as: {item.filepath}")
        if item.error:
            info.append(f"Last error: {item.error}")
        self.body.addWidget(label("\n".join(info), "Muted", wrap=True, sel=True))
        locked = item.status == M.COMPLETED or ctl.manager.is_running(item)
        for w in (self.name, self.folder):
            w.setEnabled(not locked)
        self.buttons.addStretch()
        self.buttons.addWidget(button("Cancel", slot=self.reject))
        self.buttons.addWidget(button("Save", "mdi6.check", "Primary", slot=self._save))

    def _save(self):
        it = self.item
        new_url = self.url.text().strip()
        url_changed = new_url and new_url != it.url
        with it.lock:
            if self.name.isEnabled() and self.name.text().strip() and self.name.text().strip() != it.filename:
                old_part = it.part_path
                it.filename = sanitize_filename(self.name.text().strip())
                if os.path.exists(old_part):
                    try:
                        os.replace(old_part, it.part_path)
                    except OSError:
                        pass
            if self.folder.isEnabled() and self.folder.path() and self.folder.path() != it.folder:
                old_part = it.part_path
                it.folder = self.folder.path()
                if os.path.exists(old_part):
                    try:
                        os.makedirs(it.folder, exist_ok=True)
                        os.replace(old_part, it.part_path)
                    except OSError:
                        pass
            it.referer = self.ref.text().strip()
            it.description = self.desc.text().strip()
            it.auth_user = self.user.text()
            it.auth_pass = self.pw.text()
            it.connections = self.conn.value()
        self.ctl.manager.mark_dirty()
        if url_changed:
            if self.ctl.manager.is_running(it) or it.status in (M.PAUSED, M.ERROR):
                self.ctl.manager.refresh_address(it, new_url)
            else:
                it.url = new_url
        self.accept()


# ------------------------------------------------------------- countdown
class CountdownDialog(BaseDialog):
    def __init__(self, action_label, seconds=60, parent=None):
        super().__init__(None, f"{action_label} soon", "mdi6.power", "All downloads in the queue are finished.", 440, "warning")
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.left = seconds
        self.action_label = action_label
        self.msg = label("", "H3")
        self.body.addWidget(self.msg)
        self.buttons.addStretch()
        self.buttons.addWidget(button("Cancel", slot=self.reject))
        self.buttons.addWidget(button(f"{action_label} now", obj="Danger", slot=self.accept))
        self.t = QTimer(self)
        self.t.timeout.connect(self._tick)
        self.t.start(1000)
        self._tick(first=True)

    def _tick(self, first=False):
        if not first:
            self.left -= 1
        if self.left <= 0:
            self.t.stop()
            self.accept()
            return
        self.msg.setText(f"{self.action_label} in {self.left} seconds…")


# ---------------------------------------------------------------- update
class UpdateDialog(BaseDialog):
    def __init__(self, ctl, info, parent=None):
        super().__init__(parent, f"QDM {info['version']} is available", "mdi6.update",
                         "A new version is ready. Your downloads and settings are kept.", 560)
        self.ctl = ctl
        self.info = info
        notes = QPlainTextEdit(info.get("notes") or "Bug fixes and improvements.")
        notes.setReadOnly(True)
        notes.setMaximumHeight(200)
        self.body.addWidget(notes)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.hide()
        self.body.addWidget(self.bar)
        self.status = label("", "Muted")
        self.body.addWidget(self.status)
        self.buttons.addWidget(button("Release page", obj="Link", slot=lambda: __import__("webbrowser").open(info["page"])))
        self.buttons.addStretch()
        self.buttons.addWidget(button("Later", slot=self.reject))
        self.go = button("Update now", "mdi6.download", "Primary", slot=self._update)
        self.go.setEnabled(bool(info.get("url")))
        self.buttons.addWidget(self.go)
        self._prog = (0, 0)
        self._t = QTimer(self)
        self._t.timeout.connect(self._show_prog)

    def _update(self):
        from .. import updater

        self.go.setEnabled(False)
        self.bar.show()
        self.status.setText("Downloading update…")
        self._t.start(200)

        def prog(done, total):
            self._prog = (done, total)

        run_bg(updater.download_installer, self._downloaded, self.info, prog)

    def _show_prog(self):
        d, t = self._prog
        if t:
            self.bar.setValue(int(d * 1000 / t))
            self.status.setText(f"Downloading update… {human_size(d)} of {human_size(t)}")

    def _downloaded(self, path, err):
        from .. import updater

        self._t.stop()
        if err:
            self.status.setText(f"Update failed: {err}")
            self.go.setEnabled(True)
            return
        self.status.setText("Installing… QDM will restart.")
        try:
            updater.run_installer(path)
            self.ctl.quit(force=True, exit_agent=True)
        except Exception as e:
            self.status.setText(str(e))
            self.go.setEnabled(True)
