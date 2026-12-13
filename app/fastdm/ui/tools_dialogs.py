"""ZIP preview and Site Grabber windows."""
from __future__ import annotations

import os
import threading

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QSpinBox,
    QTreeWidget,
    QTreeWidgetItem,
)

from ..config import category_for
from ..grabber import Grabber
from ..netutil import human_size
from ..zippreview import RemoteZip
from . import icons, theme
from .base import BaseDialog
from .bg import run_bg
from .dialogs import FolderPicker, looks_like_url
from .widgets import button, label, open_folder


class ZipPreviewDialog(BaseDialog):
    def __init__(self, ctl, item, size, parent=None):
        super().__init__(parent, "ZIP preview", "mdi6.zip-box-outline", f"{item.filename} – reading the file list…", 700, "warning")
        self.ctl = ctl
        self.item = item
        self.size = size
        self.zip = RemoteZip(item, ctl.settings, size)
        self.entries = []
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Name", "Size", "Packed"])
        self.tree.setRootIsDecorated(False)
        self.tree.setMinimumHeight(330)
        self.tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.body.addWidget(self.tree)
        form = QFormLayout()
        self.folder = FolderPicker(os.path.join(ctl.settings.folder_for_category("Compressed"),
                                                os.path.splitext(item.filename or "archive")[0]))
        form.addRow(label("Extract to", "Muted"), self.folder)
        self.body.addLayout(form)
        self.status = label("", "Muted", wrap=True)
        self.body.addWidget(self.status)
        self.buttons.addWidget(button("Select all", obj="Link", slot=lambda: self._check(True)))
        self.buttons.addWidget(button("None", obj="Link", slot=lambda: self._check(False)))
        self.buttons.addStretch()
        self.buttons.addWidget(button("Close", slot=self.reject))
        self.go = button("Download selected files", "mdi6.download", "Primary", slot=self._extract)
        self.go.setEnabled(False)
        self.buttons.addWidget(self.go)
        run_bg(self.zip.entries, self._loaded)

    def _loaded(self, entries, err):
        if err:
            self.subtitle_label.setText(f"Could not read the ZIP: {err}")
            return
        self.entries = [e for e in entries if not e.is_dir]
        total = sum(e.size for e in self.entries)
        self.subtitle_label.setText(f"{self.item.filename} – {len(self.entries)} files, {human_size(total)} unpacked")
        for e in self.entries:
            cat = category_for(e.name)
            row = QTreeWidgetItem([e.name, human_size(e.size, "0 B"), human_size(e.compressed, "0 B")])
            row.setIcon(0, icons.icon(theme.CATEGORY_ICONS[cat], theme.CATEGORY_COLORS[cat]))
            row.setFlags(row.flags() | Qt.ItemIsUserCheckable)
            row.setCheckState(0, Qt.Unchecked)
            row.setData(0, Qt.UserRole, e)
            if e.encrypted:
                row.setText(2, "password protected")
            self.tree.addTopLevelItem(row)
        self.go.setEnabled(True)

    def _check(self, on):
        for i in range(self.tree.topLevelItemCount()):
            self.tree.topLevelItem(i).setCheckState(0, Qt.Checked if on else Qt.Unchecked)

    def _extract(self):
        chosen = [self.tree.topLevelItem(i).data(0, Qt.UserRole) for i in range(self.tree.topLevelItemCount())
                  if self.tree.topLevelItem(i).checkState(0) == Qt.Checked]
        if not chosen:
            self.status.setText("Tick the files you want first.")
            return
        folder = self.folder.path()
        self.go.setEnabled(False)
        prog = {"n": 0, "err": []}

        def work():
            for e in chosen:
                try:
                    self.zip.extract(e, folder)
                except Exception as ex:
                    prog["err"].append(f"{e.name}: {ex}")
                prog["n"] += 1

        t = QTimer(self)
        t.timeout.connect(lambda: self.status.setText(f"Downloading {prog['n']} of {len(chosen)} files…"))
        t.start(300)

        def done(_, err):
            t.stop()
            self.go.setEnabled(True)
            msg = f"Saved {len(chosen) - len(prog['err'])} files to {folder}"
            if prog["err"]:
                msg += "\nProblems:\n" + "\n".join(prog["err"][:5])
            self.status.setText(msg)
            open_folder(folder)

        run_bg(work, done)

    def done(self, r):
        self.zip.close()
        super().done(r)


GRAB_TYPES = [("Video", "Video"), ("Music", "Music"), ("Archives", "Compressed"), ("Documents", "Documents"),
              ("Programs", "Programs"), ("Images", "Images")]


class GrabberDialog(BaseDialog):
    def __init__(self, ctl, parent=None, url=""):
        super().__init__(parent, "Site Grabber", "mdi6.spider-web",
                         "Scan a website and pick the files you want – for example all PDFs or all videos on a page.", 720)
        self.ctl = ctl
        self.grabber = None
        form = QFormLayout()
        form.setVerticalSpacing(10)
        self.url = QLineEdit(url)
        self.url.setPlaceholderText("https://example.com/downloads/")
        form.addRow(label("Start page", "Muted"), self.url)
        self.depth = QSpinBox()
        self.depth.setRange(0, 5)
        self.depth.setValue(1)
        self.depth.setSuffix(" level(s) of links")
        form.addRow(label("Explore", "Muted"), self.depth)
        self.pages = QSpinBox()
        self.pages.setRange(1, 2000)
        self.pages.setValue(150)
        form.addRow(label("Max pages", "Muted"), self.pages)
        self.stay = QCheckBox("Stay on this website")
        self.stay.setChecked(True)
        form.addRow("", self.stay)
        types = QHBoxLayout()
        types.setSpacing(14)
        self.type_boxes = {}
        for t, cat in GRAB_TYPES:
            cb = QCheckBox(t)
            cb.setChecked(t in ("Video", "Music", "Archives", "Documents", "Programs"))
            self.type_boxes[cat] = cb
            types.addWidget(cb)
        types.addStretch()
        form.addRow(label("File types", "Muted"), types)
        self.exts = QLineEdit()
        self.exts.setPlaceholderText("Extra extensions, e.g.  dwg  srt  torrent")
        form.addRow(label("Also", "Muted"), self.exts)
        self.body.addLayout(form)
        self.status = label("", "Muted")
        self.body.addWidget(self.status)
        self.buttons.addStretch()
        self.buttons.addWidget(button("Close", slot=self._close))
        self.go = button("Start scanning", "mdi6.magnify", "Primary", slot=self._start)
        self.buttons.addWidget(self.go)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._progress)

    def _start(self):
        if self.grabber:
            self.grabber.stop_event.set()
            return
        url = self.url.text().strip()
        if not looks_like_url(url):
            self.status.setText("Enter a web address that starts with http:// or https://")
            return
        cats = [c for c, cb in self.type_boxes.items() if cb.isChecked()]
        self.grabber = Grabber(self.ctl.settings, url, self.depth.value(), self.stay.isChecked(), self.pages.value(),
                               cats, self.exts.text().replace(",", " ").split())
        self.go.setText("Stop")
        self.timer.start(300)
        run_bg(self.grabber.run, self._done)

    def _progress(self):
        g = self.grabber
        if g:
            self.status.setText(f"Scanned {g.pages} pages • found {len(g.files)} files\n{g.current[:90]}")

    def _done(self, files, err):
        self.timer.stop()
        g = self.grabber
        self.grabber = None
        self.go.setText("Start scanning")
        if err:
            self.status.setText(f"Scan failed: {err}")
            return
        self.status.setText(f"Scanned {g.pages} pages • found {len(files)} files")
        if not files:
            return
        self.accept()
        self.ctl._handle_ext_batch({"links": files, "referer": self.url.text().strip(),
                                    "title": f"Site Grabber – {len(files)} files"})

    def _close(self):
        if self.grabber:
            self.grabber.stop_event.set()
        self.reject()
