"""Main window."""
from __future__ import annotations

import os

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QColor, QFont, QFontMetrics, QKeySequence, QPainter, QPainterPath, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QSplitter,
    QStackedWidget,
    QStyle,
    QStyledItemDelegate,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from .. import APP_FULL_NAME, APP_NAME, __version__
from .. import models as M
from ..config import CATEGORY_ORDER
from ..netutil import human_speed
from . import icons, theme
from .base import set_dark_titlebar
from .table import COL_ADDED, COL_ETA, COL_NAME, COL_PROGRESS, COL_SIZE, COL_SPEED, COL_STATUS, ItemRole, DownloadsModel, FilterProxy, RowDelegate
from .widgets import SearchBox, button, label, open_file, open_folder, tool_button

ModeRole = Qt.UserRole + 10
CountRole = Qt.UserRole + 11
HeaderRole = Qt.UserRole + 12


class SidebarDelegate(QStyledItemDelegate):
    def sizeHint(self, option, index):
        if index.data(HeaderRole):
            return QSize(0, 34)
        return QSize(0, 36)

    def paint(self, p, option, index):
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(option.rect).adjusted(4, 1, -4, -1)
        if index.data(HeaderRole):
            f = QFont(option.font)
            f.setPointSizeF(option.font.pointSizeF() - 1.5)
            f.setWeight(QFont.Bold)
            f.setLetterSpacing(QFont.PercentageSpacing, 108)
            p.setFont(f)
            p.setPen(theme.qc("faint"))
            p.drawText(r.adjusted(10, 8, 0, 0), Qt.AlignLeft | Qt.AlignVCenter, index.data(Qt.DisplayRole).upper())
            p.restore()
            return
        sel = option.state & QStyle.State_Selected
        hov = option.state & QStyle.State_MouseOver
        if sel or hov:
            path = QPainterPath()
            path.addRoundedRect(r, 8, 8)
            p.fillPath(path, theme.qc("selected") if sel else theme.qc("hover"))
        ic = index.data(Qt.DecorationRole)
        if ic:
            ic.paint(p, int(r.left() + 10), int(r.center().y() - 9), 18, 18)
        f = QFont(option.font)
        if sel:
            f.setWeight(QFont.DemiBold)
        p.setFont(f)
        p.setPen(theme.qc("text") if sel else theme.qc("muted") if not hov else theme.qc("text"))
        p.drawText(r.adjusted(38, 0, -40, 0), Qt.AlignLeft | Qt.AlignVCenter, index.data(Qt.DisplayRole))
        cnt = index.data(CountRole)
        if cnt:
            sf = QFont(option.font)
            sf.setPointSizeF(option.font.pointSizeF() - 1.5)
            sf.setWeight(QFont.DemiBold)
            fm = QFontMetrics(sf)
            txt = str(cnt)
            w = max(22, fm.horizontalAdvance(txt) + 12)
            pill = QRectF(r.right() - w - 8, r.center().y() - 9, w, 18)
            path = QPainterPath()
            path.addRoundedRect(pill, 9, 9)
            p.fillPath(path, theme.qc("accent") if sel else theme.qc("surface3"))
            p.setFont(sf)
            p.setPen(QColor("#ffffff") if sel else theme.qc("muted"))
            p.drawText(pill, Qt.AlignCenter, txt)
        p.restore()


class EmptyState(QWidget):
    def __init__(self, ctl):
        super().__init__()
        self.setObjectName("Content")
        lay = QVBoxLayout(self)
        lay.addStretch(2)
        lg = QLabel()
        lg.setPixmap(icons.logo_pixmap(84))
        lg.setAlignment(Qt.AlignCenter)
        lay.addWidget(lg)
        lay.addSpacing(10)
        t = label("No downloads here yet", "H1")
        t.setAlignment(Qt.AlignCenter)
        lay.addWidget(t)
        s = label("Click a download link in your browser, copy a link, or drop it here.\n"
                  "QDM will pick it up and download it at full speed.", "Muted")
        s.setAlignment(Qt.AlignCenter)
        lay.addWidget(s)
        lay.addSpacing(14)
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(button("Add URL", "mdi6.plus", "Primary", slot=ctl.add_url))
        row.addWidget(button("Batch download", "mdi6.playlist-plus", slot=ctl.batch))
        row.addStretch()
        lay.addLayout(row)
        lay.addStretch(3)


class MainWindow(QMainWindow):
    def __init__(self, ctl):
        super().__init__()
        self.ctl = ctl
        self.m = ctl.manager
        self.setWindowTitle(f"{APP_NAME} – {APP_FULL_NAME}")
        self.setWindowIcon(icons.logo_icon())
        self.resize(1240, 740)
        self.setMinimumSize(900, 520)
        self.setAcceptDrops(True)
        self._build()
        geo = ctl.settings.get("window_geometry")
        if geo:
            try:
                self.restoreGeometry(QByteArray.fromBase64(geo.encode()))
            except Exception:
                pass

    # ------------------------------------------------------------ layout
    def _build(self):
        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._header())
        split = QSplitter(Qt.Horizontal)
        split.setHandleWidth(1)
        split.setChildrenCollapsible(False)
        split.addWidget(self._sidebar())
        split.addWidget(self._content())
        split.setStretchFactor(1, 1)
        split.setSizes([self.ctl.settings.get("sidebar_width") or 210, 1000])
        self.split = split
        root.addWidget(split, 1)
        root.addWidget(self._statusbar())
        self.setCentralWidget(central)
        self._shortcuts()

    def _header(self):
        h = QFrame()
        h.setObjectName("Header")
        h.setFixedHeight(64)
        lay = QHBoxLayout(h)
        lay.setContentsMargins(18, 0, 14, 0)
        lay.setSpacing(4)
        logo = QLabel()
        logo.setPixmap(icons.logo_pixmap(32))
        lay.addWidget(logo)
        lay.addSpacing(6)
        tl = QVBoxLayout()
        tl.setSpacing(0)
        tl.addStretch()
        tl.addWidget(label(APP_NAME, "AppTitle"))
        tl.addWidget(label(APP_FULL_NAME, "AppTitle2"))
        tl.addStretch()
        lay.addLayout(tl)
        lay.addSpacing(22)
        add = tool_button("Add URL", "mdi6.plus", "Add a new download (Ctrl+N)", self.ctl.add_url, obj="Primary")
        lay.addWidget(add)
        lay.addSpacing(8)
        c = self.ctl
        self.b_resume = tool_button("Resume", "mdi6.play", "Resume selected (Ctrl+R)", c.resume_selected)
        self.b_pause = tool_button("Pause", "mdi6.pause", "Pause selected (Ctrl+P)", c.pause_selected)
        self.b_stopall = tool_button("Stop all", "mdi6.stop", "Pause every download", c.pause_all)
        self.b_delete = tool_button("Delete", "mdi6.delete-outline", "Delete selected (Del)", c.delete_selected)
        for b in (self.b_resume, self.b_pause, self.b_stopall, self.b_delete):
            lay.addWidget(b)
        sep = QFrame()
        sep.setObjectName("ToolSep")
        sep.setFixedSize(1, 26)
        lay.addSpacing(4)
        lay.addWidget(sep)
        lay.addSpacing(4)
        self.b_sched = tool_button("Scheduler", "mdi6.calendar-clock", "Queues & scheduler", c.show_queues)
        self.b_batch = tool_button("Batch", "mdi6.playlist-plus", "Batch download (Ctrl+B)", c.batch)
        self.b_grab = tool_button("Grabber", "mdi6.spider-web", "Site Grabber – find files on a website", c.grabber)
        self.b_settings = tool_button("Settings", "mdi6.cog-outline", "Settings (Ctrl+,)", c.show_settings)
        for b in (self.b_sched, self.b_batch, self.b_grab, self.b_settings):
            lay.addWidget(b)
        lay.addStretch()
        self.search = SearchBox()
        self.search.textChanged.connect(lambda t: self.proxy.set_text(t))
        lay.addWidget(self.search)
        lay.addSpacing(6)
        self.b_theme = tool_button("", "mdi6.palette-outline", "Theme")
        self.b_theme.setPopupMode(self.b_theme.ToolButtonPopupMode.InstantPopup)
        tmenu = QMenu(self)
        cur = c.settings.get("theme") or "dark"
        for key, (name, pal) in theme.THEMES.items():
            a = tmenu.addAction(icons.icon("mdi6.circle", pal["accent"]), name, lambda k=key: c.set_theme(k))
            a.setCheckable(True)
            a.setChecked(key == cur)
        self.b_theme.setMenu(tmenu)
        lay.addWidget(self.b_theme)
        more = tool_button("", "mdi6.dots-horizontal", "More")
        more.setPopupMode(more.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(self)
        menu.addAction(icons.icon("mdi6.import"), "Import links from file…", c.import_links)
        menu.addAction(icons.icon("mdi6.export"), "Export download list…", c.export_links)
        menu.addSeparator()
        menu.addAction(icons.icon("mdi6.check-all"), "Delete all completed", c.delete_completed)
        menu.addAction(icons.icon("mdi6.play-pause"), "Resume all", c.resume_all)
        menu.addSeparator()
        c.fill_notice_menu(menu.addMenu(icons.icon("mdi6.bell-outline"), "When a download finishes"))
        menu.addAction(c.keep_awake_action(menu))
        menu.addSeparator()
        menu.addAction(icons.icon("mdi6.puzzle-outline"), "Install browser extension…", c.extension_help)
        menu.addAction(icons.icon("mdi6.update"), "Check for updates", lambda: c.check_updates(manual=True))
        menu.addAction(icons.icon("mdi6.information-outline"), f"About {APP_NAME}", lambda: c.show_settings(9))
        menu.addSeparator()
        menu.addAction(icons.icon("mdi6.power"), "Exit", lambda: c.quit(force=True, exit_agent=True))
        more.setMenu(menu)
        lay.addWidget(more)
        return h

    def _sidebar(self):
        sb = QListWidget()
        sb.setObjectName("Sidebar")
        sb.setItemDelegate(SidebarDelegate(sb))
        sb.setMouseTracking(True)
        sb.setMinimumWidth(180)
        sb.setMaximumWidth(320)
        sb.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        sb.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.sidebar = sb
        self._rebuild_sidebar()
        sb.currentItemChanged.connect(self._sidebar_changed)
        sb.setCurrentRow(1)
        return sb

    def _add_side(self, text, ic, mode, color=None):
        li = QListWidgetItem(icons.icon(ic, color or theme.c("muted")), text)
        li.setData(ModeRole, mode)
        self.sidebar.addItem(li)
        return li

    def _add_head(self, text):
        li = QListWidgetItem(text)
        li.setData(HeaderRole, True)
        li.setFlags(Qt.NoItemFlags)
        self.sidebar.addItem(li)

    def _rebuild_sidebar(self):
        sb = self.sidebar
        cur = sb.currentItem().data(ModeRole) if sb.currentItem() else ("all", None)
        sb.blockSignals(True)
        sb.clear()
        self._add_head("Downloads")
        self._add_side("All downloads", "mdi6.format-list-bulleted", ("all", None))
        self._add_side("Downloading", "mdi6.progress-download", ("downloading", None))
        self._add_side("Completed", "mdi6.check-all", ("finished", None))
        self._add_side("Unfinished", "mdi6.timer-sand", ("unfinished", None))
        self._add_head("Categories")
        for cat in CATEGORY_ORDER:
            self._add_side(cat, theme.CATEGORY_ICONS[cat], ("category", cat), theme.CATEGORY_COLORS[cat])
        self._add_head("Queues")
        for q in self.m.queues:
            self._add_side(q["name"], "mdi6.tray-full", ("queue", q["id"]))
        for i in range(sb.count()):
            if sb.item(i).data(ModeRole) == cur:
                sb.setCurrentRow(i)
                break
        else:
            sb.setCurrentRow(1)
        sb.blockSignals(False)
        self.update_counts()

    def _sidebar_changed(self, cur, prev):
        if cur is None or cur.data(HeaderRole):
            return
        kind, val = cur.data(ModeRole)
        self.proxy.set_mode(kind, val)
        self._update_empty()

    def _content(self):
        w = QWidget()
        w.setObjectName("Content")
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.model = DownloadsModel(self.m)
        self.proxy = FilterProxy()
        self.proxy.setSourceModel(self.model)
        t = QTableView()
        t.setModel(self.proxy)
        t.setItemDelegate(RowDelegate(t))
        t.setSelectionBehavior(QAbstractItemView.SelectRows)
        t.setSelectionMode(QAbstractItemView.ExtendedSelection)
        t.setShowGrid(False)
        t.setMouseTracking(True)
        t.setSortingEnabled(True)
        t.setWordWrap(False)
        t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        t.setContextMenuPolicy(Qt.CustomContextMenu)
        t.customContextMenuRequested.connect(self._context_menu)
        t.doubleClicked.connect(self._double_click)
        t.verticalHeader().hide()
        t.verticalHeader().setDefaultSectionSize(RowDelegate.ROW_H)
        t.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        t.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        hh = t.horizontalHeader()
        hh.setHighlightSections(False)
        hh.setSectionResizeMode(COL_NAME, QHeaderView.Stretch)
        for col, wdt in ((COL_SIZE, 100), (COL_PROGRESS, 170), (COL_SPEED, 110), (COL_ETA, 110), (COL_STATUS, 130), (COL_ADDED, 110)):
            hh.setSectionResizeMode(col, QHeaderView.Interactive)
            t.setColumnWidth(col, wdt)
        hh.setMinimumSectionSize(60)
        t.sortByColumn(COL_ADDED, Qt.DescendingOrder)
        t.selectionModel().selectionChanged.connect(lambda *_: self.update_buttons())
        st = self.ctl.settings.get("column_state")
        if st:
            try:
                hh.restoreState(QByteArray.fromBase64(st.encode()))
                hh.setSectionResizeMode(COL_NAME, QHeaderView.Stretch)
            except Exception:
                pass
        self.table = t
        self.stack = QStackedWidget()
        self.stack.addWidget(t)
        self.empty = EmptyState(self.ctl)
        self.stack.addWidget(self.empty)
        lay.addWidget(self.stack)
        self._cb_added = lambda it: QTimer.singleShot(0, self._after_add)
        self._cb_removed = lambda it: QTimer.singleShot(0, self._update_empty)
        self.m.on.added.append(self._cb_added)
        self.m.on.removed.append(self._cb_removed)
        self._update_empty()
        return w

    def _after_add(self):
        self.table.sortByColumn(self.table.horizontalHeader().sortIndicatorSection(),
                                self.table.horizontalHeader().sortIndicatorOrder())
        self._update_empty()

    def _statusbar(self):
        f = QFrame()
        f.setObjectName("StatusBar")
        f.setFixedHeight(32)
        lay = QHBoxLayout(f)
        lay.setContentsMargins(16, 0, 16, 0)
        lay.setSpacing(16)
        self.s_speed = label("", "StatusText")
        self.s_active = label("", "StatusText")
        self.s_limit = label("", "StatusText")
        self.s_ext = label("", "StatusText")
        lay.addWidget(self.s_speed)
        lay.addWidget(self.s_active)
        lay.addWidget(self.s_limit)
        lay.addStretch()
        lay.addWidget(self.s_ext)
        lay.addWidget(label(f"v{__version__}", "StatusText"))
        return f

    def _shortcuts(self):
        c = self.ctl
        for seq, fn in (
            ("Ctrl+N", c.add_url),
            ("Ctrl+B", c.batch),
            ("Ctrl+R", c.resume_selected),
            ("Ctrl+P", c.pause_selected),
            ("Delete", c.delete_selected),
            ("Shift+Delete", lambda: c.delete_selected(with_file=True)),
            ("Ctrl+,", c.show_settings),
            ("Ctrl+F", lambda: (self.search.setFocus(), self.search.selectAll())),
            ("Ctrl+A", self.table.selectAll),
            ("Return", self._open_selected),
            ("Ctrl+O", lambda: [open_folder(it.filepath or it.path or it.folder) for it in self.selected()[:1]]),
        ):
            QShortcut(QKeySequence(seq), self, fn)
        paste = QShortcut(QKeySequence.Paste, self.table)
        paste.activated.connect(c.paste_url)

    # ------------------------------------------------------------- state
    def selected(self) -> list:
        out = []
        for idx in self.table.selectionModel().selectedRows():
            it = idx.data(ItemRole)
            if it:
                out.append(it)
        return out

    def select_item(self, item):
        for r in range(self.proxy.rowCount()):
            idx = self.proxy.index(r, 0)
            if idx.data(ItemRole) is item:
                self.table.selectRow(r)
                self.table.scrollTo(idx)
                return

    def refresh(self):
        self.model.refresh()
        self.table.viewport().update()
        self.update_counts()
        self.update_buttons()
        sp = self.m.total_speed()
        n = self.m.active_count()
        self.s_speed.setText(f"↓  {human_speed(sp) or '0 B/s'}")
        self.s_active.setText(f"{n} active" if n else "Idle")
        s = self.ctl.settings
        self.s_limit.setText(f"Speed limit: {s.get('speed_limit_kbps')} KB/s" if s.get("speed_limit_enabled") else "")
        self.s_ext.setText(self.ctl.extension_status())

    def update_counts(self):
        items = self.m.items
        counts = {
            ("all", None): len(items),
            ("downloading", None): sum(1 for i in items if i.status in M.ACTIVE_STATES or i.status == M.QUEUED),
            ("finished", None): sum(1 for i in items if i.status in (M.COMPLETED, M.SCANNING)),
            ("unfinished", None): sum(1 for i in items if i.status not in (M.COMPLETED, M.SCANNING)),
        }
        for cat in CATEGORY_ORDER:
            counts[("category", cat)] = sum(1 for i in items if i.category == cat)
        for q in self.m.queues:
            counts[("queue", q["id"])] = sum(1 for i in items if i.queue == q["id"])
        for i in range(self.sidebar.count()):
            li = self.sidebar.item(i)
            mode = li.data(ModeRole)
            if mode is not None:
                v = counts.get(tuple(mode), 0)
                if li.data(CountRole) != v:
                    li.setData(CountRole, v)

    def update_buttons(self):
        sel = self.selected()
        self.b_resume.setEnabled(any(i.status != M.COMPLETED and not self.m.is_running(i) for i in sel))
        self.b_pause.setEnabled(any(self.m.is_running(i) or i.status == M.QUEUED for i in sel))
        self.b_delete.setEnabled(bool(sel))
        self.b_stopall.setEnabled(self.m.active_count() > 0 or any(q.get("running") for q in self.m.queues))

    def _update_empty(self):
        self.stack.setCurrentIndex(0 if self.proxy.rowCount() else 1)

    # ------------------------------------------------------------ actions
    def _double_click(self, idx):
        it = idx.data(ItemRole)
        if not it:
            return
        if it.status == M.COMPLETED:
            if not open_file(it.filepath):
                QMessageBox.information(self, APP_NAME, "The file was moved or deleted.")
        else:
            self.ctl.show_progress(it)

    def _open_selected(self):
        sel = self.selected()
        if sel:
            idx = self.table.currentIndex()
            self._double_click(idx)

    def _context_menu(self, pos):
        sel = self.selected()
        if not sel:
            return
        it = sel[0]
        c = self.ctl
        m = QMenu(self)
        done = it.status == M.COMPLETED
        if done:
            m.addAction(icons.icon("mdi6.open-in-new"), "Open", lambda: open_file(it.filepath))
        def folder_target():
            if it.filepath and os.path.exists(it.filepath):
                return it.filepath
            if it.filename and os.path.exists(it.part_path):
                return it.part_path
            return it.folder

        m.addAction(icons.icon("mdi6.folder-open-outline"), "Open folder", lambda: open_folder(folder_target()))
        m.addSeparator()
        if any(not self.m.is_running(i) and i.status != M.COMPLETED for i in sel):
            m.addAction(icons.icon("mdi6.play"), "Resume", c.resume_selected)
        if any(self.m.is_running(i) for i in sel):
            m.addAction(icons.icon("mdi6.pause"), "Pause", c.pause_selected)
        if not done:
            m.addAction(icons.icon("mdi6.chart-timeline-variant"), "Show progress", lambda: c.show_progress(it))
        m.addAction(icons.icon("mdi6.restart"), "Download again", lambda: [self.m.restart(i) for i in sel])
        if not done and it.kind == M.KIND_HTTP:
            m.addAction(icons.icon("mdi6.refresh"), "Refresh download address…", lambda: c.refresh_address(it))
        if it.kind == M.KIND_HTTP and (it.filename or "").lower().endswith(".zip"):
            m.addAction(icons.icon("mdi6.zip-box-outline"), "Preview ZIP contents…", lambda: c.zip_preview(it))
        qm = m.addMenu(icons.icon("mdi6.tray-full"), "Move to queue")
        for q in self.m.queues:
            qm.addAction(q["name"], lambda qid=q["id"]: [self.m.move_to_queue(i, qid) for i in sel])
        qm.addSeparator()
        qm.addAction("Remove from queue", lambda: [self.m.move_to_queue(i, "") for i in sel])
        m.addSeparator()
        m.addAction(icons.icon("mdi6.content-copy"), "Copy address", lambda: QApplication.clipboard().setText("\n".join(i.url for i in sel)))
        m.addAction(icons.icon("mdi6.pencil-outline"), "Properties…", lambda: c.show_properties(it))
        m.addSeparator()
        m.addAction(icons.colored("mdi6.delete-outline", "danger"), "Delete from list", c.delete_selected)
        m.addAction(icons.colored("mdi6.delete-forever-outline", "danger"), "Delete with file", lambda: c.delete_selected(with_file=True))
        m.exec(self.table.viewport().mapToGlobal(pos))

    # ------------------------------------------------------------- events
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls() or e.mimeData().hasText():
            e.acceptProposedAction()

    def dropEvent(self, e):
        md = e.mimeData()
        urls = [u.toString() for u in md.urls() if u.scheme() in ("http", "https", "ftp")] if md.hasUrls() else []
        if not urls and md.hasText():
            urls = [t.strip() for t in md.text().split() if t.strip().startswith(("http://", "https://", "ftp://"))]
        if len(urls) == 1:
            self.ctl.new_download(urls[0])
        elif urls:
            self.ctl.batch(text="\n".join(urls))

    def resizeEvent(self, e):
        compact = self.width() < 1400
        for b in (self.b_resume, self.b_pause, self.b_stopall, self.b_delete, self.b_sched, self.b_batch, self.b_grab, self.b_settings):
            b.setToolButtonStyle(Qt.ToolButtonIconOnly if compact else Qt.ToolButtonTextBesideIcon)
        super().resizeEvent(e)

    def showEvent(self, e):
        set_dark_titlebar(self)
        super().showEvent(e)

    def detach(self):
        """Disconnect from the manager before this window is thrown away."""
        for lst, fn in ((self.m.on.added, self._cb_added), (self.m.on.removed, self._cb_removed),
                        (self.m.on.added, self.model._added), (self.m.on.removed, self.model._removed)):
            if fn in lst:
                lst.remove(fn)

    def save_state(self):
        s = self.ctl.settings
        s.set("window_geometry", bytes(self.saveGeometry().toBase64()).decode())
        s.set("column_state", bytes(self.table.horizontalHeader().saveState().toBase64()).decode())
        s.set("sidebar_width", self.split.sizes()[0])

    def closeEvent(self, e):
        self.save_state()
        if getattr(self.ctl, "agent_mode", False) and not self.ctl.quitting:
            e.ignore()
            self.hide()  # QDM closes itself a minute later if nothing is downloading
            return
        if self.ctl.settings.get("minimize_to_tray") and self.ctl.tray_available() and not self.ctl.quitting:
            e.ignore()
            self.hide()
            self.ctl.tray_hint()
            return
        e.accept()
        self.ctl.quit(force=True)
