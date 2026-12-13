"""Queues & Scheduler window (like IDM's Scheduler)."""
from __future__ import annotations

from PySide6.QtCore import QDate, QSize, Qt, QTime, QTimer
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QListWidget,
    QListWidgetItem,
    QRadioButton,
    QSpinBox,
    QTabWidget,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from .. import models as M
from ..manager import MAIN_QUEUE
from ..netutil import human_size
from . import icons, theme
from .base import BaseDialog
from .widgets import button, label

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
AFTER = [("none", "Do nothing"), ("exit", "Exit FastDM"), ("sleep", "Sleep"), ("hibernate", "Hibernate"),
         ("shutdown", "Shut down the computer")]


class QueuesDialog(BaseDialog):
    def __init__(self, ctl, parent=None, select=MAIN_QUEUE):
        super().__init__(parent, "Queues & Scheduler", "mdi6.calendar-clock",
                         "Put downloads in a queue and let FastDM start them at the time you choose.", 900)
        self.setMinimumHeight(560)
        self.ctl = ctl
        self.m = ctl.manager
        self.q = None
        self._loading = False
        row = QHBoxLayout()
        row.setSpacing(14)
        left = QVBoxLayout()
        self.qlist = QListWidget()
        self.qlist.setFixedWidth(220)
        self.qlist.setIconSize(QSize(18, 18))
        left.addWidget(self.qlist, 1)
        lb = QHBoxLayout()
        lb.addWidget(button("New", "mdi6.plus", slot=self._new))
        self.del_btn = button("Delete", "mdi6.delete-outline", slot=self._delete)
        lb.addWidget(self.del_btn)
        left.addLayout(lb)
        row.addLayout(left)

        right = QVBoxLayout()
        head = QHBoxLayout()
        self.qname = label("", "H2")
        self.qstate = label("", "Pill")
        head.addWidget(self.qname)
        head.addWidget(self.qstate)
        head.addStretch()
        self.start_btn = button("Start now", "mdi6.play", "Primary", slot=self._start)
        self.stop_btn = button("Stop", "mdi6.stop", slot=self._stop)
        head.addWidget(self.stop_btn)
        head.addWidget(self.start_btn)
        right.addLayout(head)
        tabs = QTabWidget()
        # schedule
        sw = QWidget()
        sf = QFormLayout(sw)
        sf.setContentsMargins(16, 16, 16, 16)
        sf.setVerticalSpacing(12)
        self.enabled = QCheckBox("Start this queue automatically")
        sf.addRow(self.enabled)
        modes = QHBoxLayout()
        self.once = QRadioButton("Once on")
        self.daily = QRadioButton("Daily")
        self._mg = QButtonGroup(self)
        self._mg.addButton(self.once)
        self._mg.addButton(self.daily)
        self.date = QDateEdit()
        self.date.setCalendarPopup(True)
        self.date.setDisplayFormat("dd MMM yyyy")
        modes.addWidget(self.once)
        modes.addWidget(self.date)
        modes.addSpacing(16)
        modes.addWidget(self.daily)
        modes.addStretch()
        sf.addRow(label("Repeat", "Muted"), modes)
        days = QHBoxLayout()
        days.setSpacing(4)
        self.day_boxes = []
        for d in DAYS:
            cb = QCheckBox(d)
            self.day_boxes.append(cb)
            days.addWidget(cb)
        days.addStretch()
        sf.addRow(label("Days", "Muted"), days)
        self.start_time = QTimeEdit()
        self.start_time.setDisplayFormat("hh:mm AP")
        sf.addRow(label("Start at", "Muted"), self.start_time)
        st = QHBoxLayout()
        self.stop_on = QCheckBox("Stop at")
        self.stop_time = QTimeEdit()
        self.stop_time.setDisplayFormat("hh:mm AP")
        st.addWidget(self.stop_on)
        st.addWidget(self.stop_time)
        st.addStretch()
        sf.addRow(label("Stop", "Muted"), st)
        self.retry = QCheckBox("Retry downloads that failed")
        sf.addRow(self.retry)
        self.after = QComboBox()
        for k, t in AFTER:
            self.after.addItem(t, k)
        sf.addRow(label("When finished", "Muted"), self.after)
        tabs.addTab(sw, "Schedule")
        # files
        fw = QWidget()
        fl = QVBoxLayout(fw)
        fl.setContentsMargins(12, 12, 12, 12)
        self.files = QListWidget()
        self.files.setIconSize(QSize(24, 24))
        fl.addWidget(self.files, 1)
        fb = QHBoxLayout()
        fb.addWidget(button("", "mdi6.arrow-up", tip="Move up", slot=lambda: self._move(-1)))
        fb.addWidget(button("", "mdi6.arrow-down", tip="Move down", slot=lambda: self._move(1)))
        fb.addWidget(button("Remove from queue", "mdi6.tray-remove", slot=self._remove_file))
        fb.addStretch()
        fl.addLayout(fb)
        tabs.addTab(fw, "Files in queue")
        # options
        ow = QWidget()
        of = QFormLayout(ow)
        of.setContentsMargins(16, 16, 16, 16)
        self.parallel = QSpinBox()
        self.parallel.setRange(1, 20)
        of.addRow(label("Download at the same time", "Muted"), self.parallel)
        of.addRow(label("Tip: add files with right-click → Move to queue, or 'Download later'.", "Muted", wrap=True))
        tabs.addTab(ow, "Options")
        right.addWidget(tabs, 1)
        row.addLayout(right, 1)
        self.body.addLayout(row, 1)
        self.buttons.addStretch()
        self.buttons.addWidget(button("Close", "mdi6.check", "Primary", slot=self.accept))

        for w in (self.enabled, self.once, self.daily, self.stop_on, self.retry, *self.day_boxes):
            w.toggled.connect(self._store)
        for w in (self.start_time, self.stop_time):
            w.timeChanged.connect(self._store)
        self.date.dateChanged.connect(self._store)
        self.after.currentIndexChanged.connect(self._store)
        self.parallel.valueChanged.connect(self._store)
        self.qlist.currentRowChanged.connect(self._select)
        self._fill(select)
        self.t = QTimer(self)
        self.t.timeout.connect(self._refresh_state)
        self.t.start(800)

    def _fill(self, select=None):
        self.qlist.blockSignals(True)
        self.qlist.clear()
        sel = 0
        for i, q in enumerate(self.m.queues):
            li = QListWidgetItem(icons.icon("mdi6.tray-full", theme.c("accent")), q["name"])
            li.setData(Qt.UserRole, q["id"])
            li.setSizeHint(QSize(0, 36))
            self.qlist.addItem(li)
            if q["id"] == select:
                sel = i
        self.qlist.blockSignals(False)
        self.qlist.setCurrentRow(sel)
        self._select(sel)

    def _select(self, row):
        if row < 0 or row >= len(self.m.queues):
            return
        self.q = self.m.queues[row]
        q = self.q
        sc = q["schedule"]
        self._loading = True
        self.qname.setText(q["name"])
        self.del_btn.setEnabled(q["id"] != MAIN_QUEUE)
        self.enabled.setChecked(sc.get("enabled", False))
        (self.once if sc.get("mode") == "once" else self.daily).setChecked(True)
        self.date.setDate(QDate.fromString(sc.get("date", ""), "yyyy-MM-dd") if sc.get("date") else QDate.currentDate())
        for i, cb in enumerate(self.day_boxes):
            cb.setChecked(i in (sc.get("days") or []))
        self.start_time.setTime(QTime.fromString(sc.get("start_time", "02:00"), "HH:mm"))
        self.stop_on.setChecked(sc.get("stop_enabled", False))
        self.stop_time.setTime(QTime.fromString(sc.get("stop_time", "08:00"), "HH:mm"))
        self.retry.setChecked(sc.get("retry_failed", True))
        self.after.setCurrentIndex(max(0, [k for k, _ in AFTER].index(sc.get("after", "none")) if sc.get("after", "none") in [k for k, _ in AFTER] else 0))
        self.parallel.setValue(int(q.get("max_parallel") or 1))
        self._loading = False
        self._fill_files()
        self._refresh_state()

    def _fill_files(self):
        self.files.clear()
        if not self.q:
            return
        for it in self.m.queue_items(self.q["id"]):
            li = QListWidgetItem(f"{it.filename or it.media_title or it.url}    —  {M.STATUS_LABELS.get(it.status, it.status)}"
                                 f"{'  •  ' + human_size(it.size) if it.size > 0 else ''}")
            li.setIcon(icons.icon(theme.CATEGORY_ICONS.get(it.category, theme.CATEGORY_ICONS["Other"]),
                                  theme.CATEGORY_COLORS.get(it.category)))
            li.setData(Qt.UserRole, it.id)
            li.setSizeHint(QSize(0, 34))
            self.files.addItem(li)

    def _refresh_state(self):
        if not self.q:
            return
        running = self.q.get("running")
        n = len(self.m.queue_items(self.q["id"]))
        self.qstate.setText(("Running" if running else "Stopped") + f"  •  {n} files")
        self.qstate.setStyleSheet(f"color: {theme.c('success') if running else theme.c('muted')};")
        self.start_btn.setEnabled(not running and n > 0)
        self.stop_btn.setEnabled(bool(running))

    def _store(self, *_):
        if self._loading or not self.q:
            return
        sc = self.q["schedule"]
        sc["enabled"] = self.enabled.isChecked()
        sc["mode"] = "once" if self.once.isChecked() else "daily"
        sc["date"] = self.date.date().toString("yyyy-MM-dd")
        sc["days"] = [i for i, cb in enumerate(self.day_boxes) if cb.isChecked()]
        sc["start_time"] = self.start_time.time().toString("HH:mm")
        sc["stop_enabled"] = self.stop_on.isChecked()
        sc["stop_time"] = self.stop_time.time().toString("HH:mm")
        sc["retry_failed"] = self.retry.isChecked()
        sc["after"] = self.after.currentData()
        self.q["max_parallel"] = self.parallel.value()
        for cb in self.day_boxes:
            cb.setEnabled(self.daily.isChecked())
        self.date.setEnabled(self.once.isChecked())
        self.m.mark_dirty()

    def _new(self):
        name, ok = QInputDialog.getText(self, "New queue", "Queue name:")
        if ok and name.strip():
            q = self.m.add_queue(name.strip())
            self._fill(q["id"])
            self.ctl.queues_changed()

    def _delete(self):
        if self.q and self.q["id"] != MAIN_QUEUE:
            self.m.delete_queue(self.q["id"])
            self._fill(MAIN_QUEUE)
            self.ctl.queues_changed()

    def _start(self):
        if self.q:
            self.m.start_queue(self.q["id"], self.retry.isChecked())
            self._refresh_state()

    def _stop(self):
        if self.q:
            self.m.stop_queue(self.q["id"])
            self._refresh_state()

    def _selected_item(self):
        li = self.files.currentItem()
        return self.m.by_id.get(li.data(Qt.UserRole)) if li else None

    def _move(self, d):
        it = self._selected_item()
        if it and self.q:
            row = self.files.currentRow()
            self.m.reorder(self.q["id"], it, d)
            self._fill_files()
            self.files.setCurrentRow(max(0, min(self.files.count() - 1, row + d)))

    def _remove_file(self):
        it = self._selected_item()
        if it:
            self.m.move_to_queue(it, "")
            self._fill_files()
            self._refresh_state()
