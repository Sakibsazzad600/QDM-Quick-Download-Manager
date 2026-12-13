"""Reusable widgets and helpers."""
from __future__ import annotations

import os
import subprocess
import sys

from PySide6.QtCore import QRectF, QSize, Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QLinearGradient, QPainter, QPainterPath
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from . import icons, theme


def open_file(path: str):
    if not path or not os.path.exists(path):
        return False
    if sys.platform.startswith("win"):
        os.startfile(path)  # noqa
    else:
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))
    return True


def open_folder(path: str):
    """Open the folder and select the file when possible."""
    if sys.platform.startswith("win") and path and os.path.exists(path):
        subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
        return
    folder = path if os.path.isdir(path) else os.path.dirname(path)
    if folder and os.path.isdir(folder):
        QDesktopServices.openUrl(QUrl.fromLocalFile(folder))


def hline():
    f = QFrame()
    f.setFixedHeight(1)
    f.setStyleSheet(f"background:{theme.c('border')};")
    return f


def label(text="", obj="", wrap=False, sel=False):
    lb = QLabel(text)
    if obj:
        lb.setObjectName(obj)
    lb.setWordWrap(wrap)
    if sel:
        lb.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return lb


def button(text="", icon_name=None, obj="", tip="", slot=None, icon_color=None):
    b = QPushButton(text)
    if icon_name:
        b.setIcon(icons.icon(icon_name, icon_color or ("#ffffff" if obj in ("Primary", "Danger") else None)))
        b.setIconSize(QSize(16, 16))
    if obj:
        b.setObjectName(obj)
    if tip:
        b.setToolTip(tip)
    if slot:
        b.clicked.connect(slot)
    b.setCursor(Qt.PointingHandCursor)
    return b


def tool_button(text, icon_name, tip="", slot=None, obj="ToolButton"):
    b = QToolButton()
    b.setObjectName(obj)
    b.setText(text)
    b.setIcon(icons.icon(icon_name, "#ffffff" if obj == "Primary" else None))
    b.setIconSize(QSize(18, 18))
    b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon if text else Qt.ToolButtonIconOnly)
    b.setToolTip(tip or text)
    b.setCursor(Qt.PointingHandCursor)
    if slot:
        b.clicked.connect(slot)
    return b


class SearchBox(QLineEdit):
    def __init__(self, placeholder="Search downloads"):
        super().__init__()
        self.setObjectName("Search")
        self.setPlaceholderText(placeholder)
        self.setClearButtonEnabled(True)
        self._ic = icons.muted("mdi6.magnify")

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        self._ic.paint(p, 9, (self.height() - 16) // 2, 16, 16)
        p.end()


class SegmentBar(QWidget):
    """Shows which parts of the file are downloaded (IDM style)."""

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(18)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.size_total = 0
        self.segments = []  # list of (start, end, pos)
        self.progress = 0.0
        self.active = set()

    def set_data(self, size, segments, progress, active_starts=()):
        self.size_total = size
        self.segments = segments
        self.progress = progress
        self.active = set(active_starts)
        self.update()

    def sizeHint(self):
        return QSize(300, 18)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        clip = QPainterPath()
        clip.addRoundedRect(r, 5, 5)
        p.setClipPath(clip)
        p.fillRect(r, theme.qc("track"))
        grad = QLinearGradient(0, 0, r.width(), 0)
        grad.setColorAt(0, theme.qc("accent"))
        grad.setColorAt(1, theme.qc("accent2"))
        if self.size_total > 0 and self.segments:
            w = r.width()
            done_total = self.size_total - sum(max(0, e - pos + 1) for s, e, pos in self.segments)
            # everything that is not part of a pending range is downloaded
            p.fillRect(r, grad)
            for s, e2, pos in self.segments:
                if pos > e2:
                    continue
                x0 = r.left() + w * pos / self.size_total
                x1 = r.left() + w * (e2 + 1) / self.size_total
                p.fillRect(QRectF(x0, r.top(), max(0.0, x1 - x0), r.height()), theme.qc("track"))
                if s in self.active:
                    hl = QColor(theme.c("accent2"))
                    hl.setAlpha(220)
                    p.fillRect(QRectF(x0 - 1, r.top(), 2.5, r.height()), hl)
            # separators between segments
            sep = QColor(theme.c("surface"))
            sep.setAlpha(160)
            for s, e2, pos in self.segments:
                x = r.left() + w * s / self.size_total
                if x > r.left() + 1:
                    p.fillRect(QRectF(x, r.top(), 1, r.height()), sep)
            _ = done_total
        else:
            p.fillRect(QRectF(r.left(), r.top(), r.width() * self.progress, r.height()), grad)
        p.end()


class Card(QFrame):
    def __init__(self, obj="Card", margins=(16, 14, 16, 14), spacing=10, horizontal=False):
        super().__init__()
        self.setObjectName(obj)
        self.lay = QHBoxLayout(self) if horizontal else QVBoxLayout(self)
        self.lay.setContentsMargins(*margins)
        self.lay.setSpacing(spacing)


class StatBlock(QWidget):
    def __init__(self, title):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        self.t = label(title.upper(), "StatLabel")
        self.v = label("—", "Stat")
        self.v.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(self.t)
        lay.addWidget(self.v)

    def set(self, text):
        self.v.setText(text)


def elide(text, width, font_metrics):
    return font_metrics.elidedText(text, Qt.ElideMiddle, width)
