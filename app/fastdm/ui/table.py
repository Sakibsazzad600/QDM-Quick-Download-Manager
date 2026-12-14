"""Downloads table: model, filtering and custom painting."""
from __future__ import annotations

import time
from datetime import datetime
from urllib.parse import urlparse

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QRectF, QSize, QSortFilterProxyModel, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QStyle, QStyledItemDelegate

from .. import models as M
from ..netutil import human_size, human_speed, human_time
from ..i18n import tr
from . import icons, theme

COLUMNS = ["Name", "Size", "Progress", "Speed", "Time left", "Status", "Added"]
COL_NAME, COL_SIZE, COL_PROGRESS, COL_SPEED, COL_ETA, COL_STATUS, COL_ADDED = range(7)
ItemRole = Qt.UserRole + 1
SortRole = Qt.UserRole + 2


def status_text(it) -> str:
    return tr(_status_text(it))


def _status_text(it) -> str:
    if it.status == M.ERROR:
        return "Error"
    if it.status == M.QUEUED:
        return "Queued"
    if it.status == M.DOWNLOADING and it.kind == M.KIND_MEDIA and it.size <= 0:
        return "Downloading"
    return M.STATUS_LABELS.get(it.status, it.status)


def status_color(it) -> str:
    return {
        M.COMPLETED: theme.c("success"),
        M.ERROR: theme.c("danger"),
        M.DOWNLOADING: theme.c("accent"),
        M.CONNECTING: theme.c("accent2"),
        M.MERGING: theme.c("accent2"),
        M.SCANNING: theme.c("accent2"),
        M.PAUSED: theme.c("warning"),
        M.QUEUED: theme.c("muted"),
    }.get(it.status, theme.c("faint"))


def subtitle(it) -> str:
    if it.status == M.ERROR and it.error:
        return it.error
    if it.message:
        return it.message
    if it.kind == M.KIND_MEDIA and it.media_title and it.media_title not in (it.filename or ""):
        return it.media_title
    host = urlparse(it.url).hostname or ""
    return host.removeprefix("www.")


class DownloadsModel(QAbstractTableModel):
    def __init__(self, manager):
        super().__init__()
        self.manager = manager
        self.rows = list(manager.items)
        manager.on.added.append(self._added)
        manager.on.removed.append(self._removed)

    def _added(self, item):
        n = len(self.rows)
        self.beginInsertRows(QModelIndex(), n, n)
        self.rows.append(item)
        self.endInsertRows()

    def _removed(self, item):
        try:
            i = self.rows.index(item)
        except ValueError:
            return
        self.beginRemoveRows(QModelIndex(), i, i)
        self.rows.pop(i)
        self.endRemoveRows()

    def refresh(self):
        if self.rows:
            self.dataChanged.emit(self.index(0, 0), self.index(len(self.rows) - 1, len(COLUMNS) - 1))

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return len(COLUMNS)

    def headerData(self, section, orient, role=Qt.DisplayRole):
        if orient == Qt.Horizontal and role == Qt.DisplayRole:
            return tr(COLUMNS[section])
        if orient == Qt.Horizontal and role == Qt.TextAlignmentRole:
            return int(Qt.AlignLeft | Qt.AlignVCenter)
        return None

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        it = self.rows[index.row()]
        col = index.column()
        if role == ItemRole:
            return it
        if role == Qt.DisplayRole:
            if col == COL_NAME:
                return it.filename or it.media_title or it.url
            if col == COL_SIZE:
                if it.size > 0:
                    return human_size(it.size)
                return "Unknown" if it.status not in (M.STOPPED, M.QUEUED) else "—"
            if col == COL_PROGRESS:
                return f"{it.progress * 100:.1f}%"
            if col == COL_SPEED:
                return human_speed(it.speed) if it.status == M.DOWNLOADING else ""
            if col == COL_ETA:
                return human_time(it.eta) if it.status == M.DOWNLOADING else ""
            if col == COL_STATUS:
                return status_text(it)
            if col == COL_ADDED:
                d = datetime.fromtimestamp(it.added)
                return d.strftime("%I:%M %p") if d.date() == datetime.now().date() else d.strftime("%d %b %Y")
        if role == SortRole:
            return {
                COL_NAME: (it.filename or "").lower(),
                COL_SIZE: it.size,
                COL_PROGRESS: it.progress,
                COL_SPEED: it.speed,
                COL_ETA: it.eta,
                COL_STATUS: it.status,
                COL_ADDED: it.added,
            }[col]
        if role == Qt.ToolTipRole:
            if col == COL_NAME:
                tip = f"{it.filename}\n{it.url}"
                if it.error:
                    tip += f"\n\n{it.error}"
                return tip
            if col == COL_ADDED:
                return datetime.fromtimestamp(it.added).strftime("%d %b %Y, %I:%M %p")
        return None


class FilterProxy(QSortFilterProxyModel):
    def __init__(self):
        super().__init__()
        self.mode = ("all", None)
        self.text = ""
        self.setSortRole(SortRole)
        self.setDynamicSortFilter(False)

    def set_mode(self, kind, value=None):
        self.mode = (kind, value)
        self.invalidateFilter()

    def set_text(self, t):
        self.text = t.lower().strip()
        self.invalidateFilter()

    def accepts(self, it) -> bool:
        kind, val = self.mode
        if kind == "downloading" and it.status not in M.ACTIVE_STATES and it.status != M.QUEUED:
            return False
        if kind == "finished" and it.status not in (M.COMPLETED, M.SCANNING):
            return False
        if kind == "unfinished" and it.status in (M.COMPLETED, M.SCANNING):
            return False
        if kind == "category" and it.category != val:
            return False
        if kind == "queue" and it.queue != val:
            return False
        if self.text:
            hay = f"{it.filename} {it.url} {it.description} {it.media_title}".lower()
            if self.text not in hay:
                return False
        return True

    def filterAcceptsRow(self, row, parent):
        it = self.sourceModel().rows[row]
        return self.accepts(it)


class RowDelegate(QStyledItemDelegate):
    """Paints every column with a modern look."""

    ROW_H = 54

    def sizeHint(self, option, index):
        return QSize(option.rect.width(), self.ROW_H)

    def paint(self, p: QPainter, option, index):
        it = index.data(ItemRole)
        if it is None:
            return
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        r = option.rect
        selected = option.state & QStyle.State_Selected
        hovered = option.state & QStyle.State_MouseOver
        bg = theme.qc("selected") if selected else (theme.qc("hover") if hovered else theme.qc("surface"))
        p.fillRect(r, bg)
        p.setPen(QPen(theme.qc("border"), 1))
        p.drawLine(r.bottomLeft(), r.bottomRight())
        col = index.column()
        font = QFont(option.font)
        if col == 0:
            if selected:
                p.fillRect(QRectF(r.left(), r.top() + 10, 3, r.height() - 20), theme.qc("accent"))
            badge = icons.file_badge(it.category, 32, it.kind)
            p.drawPixmap(r.left() + 14, r.top() + (r.height() - 32) // 2, badge)
            x = r.left() + 58
            w = r.width() - 64
            bold = QFont(font)
            bold.setWeight(QFont.DemiBold)
            fm = QFontMetrics(bold)
            p.setFont(bold)
            p.setPen(theme.qc("text"))
            name = index.data(Qt.DisplayRole) or ""
            p.drawText(QRectF(x, r.top() + 9, w, 20), Qt.AlignLeft | Qt.AlignVCenter, fm.elidedText(name, Qt.ElideMiddle, w))
            small = QFont(font)
            small.setPointSizeF(font.pointSizeF() - 1)
            p.setFont(small)
            sub = subtitle(it)
            p.setPen(theme.qc("danger") if it.status == M.ERROR else theme.qc("muted"))
            p.drawText(QRectF(x, r.top() + 28, w, 18), Qt.AlignLeft | Qt.AlignVCenter,
                       QFontMetrics(small).elidedText(sub, Qt.ElideRight, w))
        elif col == COL_PROGRESS:
            self._progress(p, r, it, font)
        elif col == COL_STATUS:
            color = QColor(status_color(it))
            p.setBrush(color)
            p.setPen(Qt.NoPen)
            cy = r.center().y()
            p.drawEllipse(QRectF(r.left() + 10, cy - 4, 8, 8))
            p.setPen(theme.qc("text"))
            p.setFont(font)
            p.drawText(QRectF(r.left() + 26, r.top(), r.width() - 30, r.height()), Qt.AlignVCenter | Qt.AlignLeft,
                       index.data(Qt.DisplayRole) or "")
        else:
            p.setFont(font)
            p.setPen(theme.qc("muted") if col in (COL_ADDED, COL_ETA) else theme.qc("text"))
            txt = index.data(Qt.DisplayRole) or ""
            p.drawText(QRectF(r.left() + 10, r.top(), r.width() - 14, r.height()), Qt.AlignVCenter | Qt.AlignLeft,
                       QFontMetrics(font).elidedText(txt, Qt.ElideRight, r.width() - 14))
        p.restore()

    def _progress(self, p, r, it, font):
        bar = QRectF(r.left() + 10, r.center().y() - 3, max(10, r.width() - 64), 6)
        path = QPainterPath()
        path.addRoundedRect(bar, 3, 3)
        p.fillPath(path, theme.qc("track"))
        prog = it.progress
        indeterminate = it.status in (M.DOWNLOADING, M.CONNECTING) and it.size <= 0
        if indeterminate:
            t = (time.monotonic() % 1.6) / 1.6
            seg = bar.width() * 0.3
            x = bar.left() + (bar.width() + seg) * t - seg
            fill = QRectF(max(bar.left(), x), bar.top(), min(seg, bar.right() - max(bar.left(), x)), bar.height())
        else:
            fill = QRectF(bar.left(), bar.top(), bar.width() * prog, bar.height())
        if fill.width() > 0:
            fpath = QPainterPath()
            fpath.addRoundedRect(fill, 3, 3)
            if it.status == M.COMPLETED:
                p.fillPath(fpath, theme.qc("success"))
            elif it.status == M.ERROR:
                p.fillPath(fpath, theme.qc("danger"))
            elif it.status in (M.PAUSED, M.STOPPED, M.QUEUED):
                p.fillPath(fpath, theme.qc("warning") if it.status == M.PAUSED else theme.qc("faint"))
            else:
                g = QLinearGradient(bar.left(), 0, bar.right(), 0)
                g.setColorAt(0, theme.qc("accent"))
                g.setColorAt(1, theme.qc("accent2"))
                p.fillPath(fpath, g)
        p.setPen(theme.qc("muted"))
        small = QFont(font)
        small.setPointSizeF(font.pointSizeF() - 0.5)
        p.setFont(small)
        txt = "" if indeterminate else f"{int(prog * 100)}%"
        p.drawText(QRectF(bar.right() + 8, r.top(), 46, r.height()), Qt.AlignVCenter | Qt.AlignLeft, txt)
