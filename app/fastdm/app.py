"""Application controller: wires the manager, windows, tray, browser API and clipboard together."""
from __future__ import annotations

import logging
import os
import subprocess
import sys
import time
import webbrowser
from urllib.parse import urlparse

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QGuiApplication
from PySide6.QtWidgets import QApplication, QFileDialog, QMenu, QMessageBox, QSystemTrayIcon

from . import APP_NAME, LEGACY_NAME, __version__, agentlink, i18n, media
from . import models as M
from .config import IS_WINDOWS, Settings, category_for, file_ext, resource_path
from .manager import DownloadManager
from .models import DownloadItem
from .server import ApiServer
from .ui import icons, theme
from .ui.bg import Invoker, _get_bridge, run_bg
from .ui.dialogs import (
    AddUrlDialog,
    BatchDialog,
    CompleteDialog,
    CountdownDialog,
    DownloadInfoDialog,
    LinksDialog,
    MediaDialog,
    ProgressDialog,
    PropertiesDialog,
    UpdateDialog,
    looks_like_url,
)
from .ui.main_window import MainWindow

log = logging.getLogger("fastdm.app")

IDLE_EXIT_SECONDS = int(os.environ.get("QDM_IDLE_EXIT", "60"))


class Controller:
    def __init__(self, app: QApplication, start_hidden=False, from_agent=False, use_agent=True):
        self.app = app
        self.quitting = False
        self.settings = Settings()
        i18n.set_language(self.settings.get("language") or "en")
        i18n.install(app)
        theme.set_theme(self.settings.get("theme"))
        theme.apply(app)
        app.setWindowIcon(icons.logo_icon())
        _get_bridge()
        self.invoke = Invoker()
        self.manager = DownloadManager(self.settings)
        self.manager.on.completed.append(self._completed)
        self.manager.on.failed.append(self._failed)
        self.manager.on.queue_done.append(self._queue_done)
        self.progress_dialogs: dict[str, ProgressDialog] = {}
        self._open_dialogs = 0
        self._complete_dialogs = []  # keep a reference, or Qt deletes the window right away
        self._update_dialog_open = False
        self._skipped_update = ""  # "Later" hides that version until QDM restarts
        self._last_clip = QGuiApplication.clipboard().text()
        self._ignore_clip_until = 0.0
        self._ext_last_seen = 0.0
        # Agent mode: QDMAgent.exe keeps the tray and the extension port; QDM runs only while needed.
        self.agent_mode = use_agent and (from_agent or agentlink.is_alive() or (
            agentlink.agent_exe() is not None and agentlink.start()))
        self._idle_since = None
        self.window = MainWindow(self)
        if self.agent_mode:
            self.tray = None
        else:
            self._make_tray()
        self.server = ApiServer(self, self._api_port())
        self.server.start()
        self._write_agent_state()
        QGuiApplication.clipboard().dataChanged.connect(self._clipboard_changed)
        self.timer = QTimer()
        self.timer.timeout.connect(self._tick)
        self.timer.start(500)
        self._sync_autostart()
        if not start_hidden:
            self.window.show()
        QTimer.singleShot(4000, self._startup_checks)
        # QDM mostly lives in the tray, so look for a new version every few hours too
        self.update_timer = QTimer()
        self.update_timer.timeout.connect(self._periodic_update_check)
        self.update_timer.start(4 * 3600 * 1000)

    # ------------------------------------------------------------- agent
    def _api_port(self):
        port = int(self.settings.get("server_port"))
        return port + 1 if self.agent_mode else port

    def agent_token(self):
        return agentlink.token() if self.agent_mode else ""

    def on_control(self, data):
        self.invoke(self.handle_message, (data or {}).get("cmd") or "")

    def _agent_labels(self):
        tr = i18n.tr
        return {"menu_open": tr("Open QDM"), "menu_add": tr("Add URL…"), "menu_exit": tr("Exit")}

    def _write_agent_state(self):
        if not self.agent_mode:
            return
        s = self.settings
        info = self.ping_info(touch=False)
        agentlink.write_state(
            int(s.get("server_port")), bool(s.get("clipboard_monitor")), s.get("capture_exts") or [],
            self.manager.next_schedule_start(), self._agent_labels(), info)

    def _busy(self) -> bool:
        if self.window.isVisible() or self._open_dialogs or self._complete_dialogs or self._update_dialog_open:
            return True
        if self.app.activeModalWidget() is not None or self.manager.active_count():
            return True
        if any(q.get("running") for q in self.manager.queues):
            return True
        return any(d.isVisible() for d in self.progress_dialogs.values())

    @staticmethod
    def _trim_memory():
        if sys.platform.startswith("win"):
            try:
                import ctypes

                k32 = ctypes.windll.kernel32
                k32.SetProcessWorkingSetSize(k32.GetCurrentProcess(), ctypes.c_size_t(-1), ctypes.c_size_t(-1))
            except Exception:
                pass

    def _check_idle_exit(self):
        """In agent mode QDM closes itself a minute after there is nothing left to do."""
        if not self.agent_mode or self.quitting:
            return
        if self._busy():
            self._idle_since = None
            return
        now = time.time()
        if self._idle_since is None:
            self._idle_since = now
        elif now - self._idle_since >= IDLE_EXIT_SECONDS:
            log.info("idle for %ss in agent mode: closing", IDLE_EXIT_SECONDS)
            self.quit(force=True)

    # ------------------------------------------------------------- loop
    def _tick(self):
        try:
            self.manager.tick()
            if self.window.isVisible():
                self.window.refresh()
            self._update_tray_tip()
            self._update_awake()
            self._tick_n = getattr(self, "_tick_n", 0) + 1
            if self._tick_n % 4 == 0:  # every 2 s
                self._write_agent_state()
                self._check_idle_exit()
            if self._tick_n % 120 == 0 and not self.window.isVisible():
                self._trim_memory()  # downloading with the window closed: give unused memory back
        except Exception:
            log.exception("tick failed")

    # ------------------------------------------------------------ tray
    def tray_available(self):
        return QSystemTrayIcon.isSystemTrayAvailable() and self.tray is not None

    def _make_tray(self):
        self.tray = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        t = QSystemTrayIcon(icons.logo_icon())
        menu = QMenu()
        menu.addAction(icons.logo_icon(), f"Open {APP_NAME}", self.show_window)
        menu.addAction(icons.icon("mdi6.plus"), "Add URL…", self.add_url)
        menu.addSeparator()
        menu.addAction(icons.icon("mdi6.play-pause"), "Resume all", self.resume_all)
        menu.addAction(icons.icon("mdi6.pause"), "Pause all", self.pause_all)
        self.tray_limit = QAction("Speed limiter", menu)
        self.tray_limit.setCheckable(True)
        self.tray_limit.setChecked(bool(self.settings.get("speed_limit_enabled")))
        self.tray_limit.toggled.connect(self._toggle_limit)
        menu.addAction(self.tray_limit)
        menu.addSeparator()
        self.fill_notice_menu(menu.addMenu(icons.icon("mdi6.bell-outline"), "When a download finishes"))
        menu.addAction(self.keep_awake_action(menu))
        menu.addSeparator()
        menu.addAction(icons.icon("mdi6.power"), "Exit", lambda: self.quit(force=True))
        t.setContextMenu(menu)
        t.activated.connect(lambda r: self.show_window() if r in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick) else None)
        t.messageClicked.connect(self.show_window)
        t.setToolTip(APP_NAME)
        t.show()
        self.tray = t
        self._tray_menu = menu

    NOTICES = (("box", "Show a box in the middle (like IDM)"),
               ("corner", "Show a small notification (bottom-right)"),
               ("off", "Show nothing"))

    def fill_notice_menu(self, m):
        """Radio menu for the finish notice; rebuilt every time it opens so it is always current."""
        from PySide6.QtGui import QActionGroup

        def refresh():
            m.clear()
            grp = QActionGroup(m)
            cur = self.settings.get("done_notice") or "box"
            for key, text in self.NOTICES:
                a = m.addAction(text, lambda k=key: self.set_done_notice(k))
                a.setCheckable(True)
                a.setChecked(key == cur)
                grp.addAction(a)

        m.aboutToShow.connect(refresh)
        refresh()
        return m

    def set_done_notice(self, key):
        self.settings.set("done_notice", key)
        self.settings.save()

    def keep_awake_action(self, parent):
        a = QAction(icons.icon("mdi6.coffee-outline"), "Keep PC awake while downloading", parent)
        a.setCheckable(True)
        a.setChecked(bool(self.settings.get("keep_awake")))
        a.toggled.connect(self.set_keep_awake)
        self._awake_actions = [x for x in getattr(self, "_awake_actions", []) if x is not None] + [a]
        return a

    def set_keep_awake(self, on):
        self.settings.set("keep_awake", bool(on))
        self.settings.save()
        for a in getattr(self, "_awake_actions", []):
            try:
                if a.isChecked() != bool(on):
                    a.blockSignals(True)
                    a.setChecked(bool(on))
                    a.blockSignals(False)
            except RuntimeError:  # action belonged to a window that is gone
                pass
        self._update_awake()

    def _update_awake(self):
        """Ask Windows not to sleep only while something is downloading."""
        want = bool(self.settings.get("keep_awake")) and self.manager.active_count() > 0
        if want == getattr(self, "_awake_on", False):
            return
        self._awake_on = want
        if sys.platform.startswith("win"):
            try:
                import ctypes

                ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
                ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if want else 0))
            except Exception:
                log.exception("SetThreadExecutionState failed")
        log.info("keep awake %s", "on" if want else "off")

    def _update_tray_tip(self):
        if not self.tray:
            return
        n = self.manager.active_count()
        from .netutil import human_speed

        self.tray.setToolTip(f"{APP_NAME} – {n} downloading, {human_speed(self.manager.total_speed()) or '0 B/s'}" if n else APP_NAME)

    def tray_hint(self):
        if self.tray and not self.settings.get("_tray_hint_shown"):
            self.tray.showMessage(APP_NAME, "QDM is still running here and will catch your downloads.",
                                  icons.logo_icon(), 4000)
            self.settings.set("_tray_hint_shown", True)
            self.settings.save()

    def notify(self, title, text):
        if self.agent_mode:
            agentlink.notify(i18n.tr(title), i18n.tr(text))
            return
        if self.tray:
            self.tray.showMessage(i18n.tr(title), i18n.tr(text), icons.logo_icon(), 5000)

    def set_language(self, code):
        if code == i18n.current():
            return
        self.settings.set("language", code)
        self.settings.save()
        i18n.set_language(code)
        i18n.apply_direction(self.app)
        self._make_tray_menu_again()
        QTimer.singleShot(0, self._rebuild_ui)

    def _make_tray_menu_again(self):
        if self.tray:
            self.tray.hide()
            self._make_tray()

    def _toggle_limit(self, on):
        self.settings.set("speed_limit_enabled", on)
        self.settings.save()
        self.manager.apply_speed_limit()

    def show_window(self):
        w = self.window
        w.show()
        if w.isMinimized():
            w.showNormal()
        w.raise_()
        w.activateWindow()

    # ------------------------------------------------------- new downloads
    def add_url(self):
        d = AddUrlDialog(self.window)
        if d.exec():
            self.new_download(d.url.text().strip(), auth_user=d.user.text() if d.auth.isChecked() else "",
                              auth_pass=d.pw.text() if d.auth.isChecked() else "")

    def paste_url(self):
        text = QGuiApplication.clipboard().text().strip()
        if looks_like_url(text):
            self.new_download(text)
        elif text:
            urls = [t for t in text.split() if looks_like_url(t)]
            if urls:
                self.batch(text="\n".join(urls))

    def new_download(self, url, referer="", cookies=None, user_agent="", filename="", page_url="", kind=None,
                     auth_user="", auth_pass="", size=-1, from_browser=False, force_dialog=False, alt=None):
        url = (url or "").strip()
        if not url:
            return
        # A download waiting for a fresh address (IDM's "Refresh download address")
        waiting = self.manager.awaiting_refresh()
        if waiting and from_browser:
            target = waiting[0]
            name = filename or os.path.basename(urlparse(url).path)
            if len(waiting) == 1 or any(w.filename == name for w in waiting):
                target = next((w for w in waiting if w.filename == name), waiting[0])
                self.manager.refresh_address(target, url, referer, cookies, user_agent)
                self.notify("Download address updated", target.filename)
                self.show_window()
                self.window.select_item(target)
                return
        dup = self.manager.find_duplicate(url)
        if dup:
            r = QMessageBox.question(
                self.window, APP_NAME,
                f"This link is already in your list:\n\n{dup.filename}\n\nResume the existing download?",
                QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel, QMessageBox.Yes)
            if r == QMessageBox.Cancel:
                return
            if r == QMessageBox.Yes:
                if cookies:
                    dup.cookies = cookies
                if referer:
                    dup.referer = referer
                self.manager.start(dup)
                self.show_window()
                self.window.select_item(dup)
                return
        item = DownloadItem(url=url, referer=referer or "", cookies=cookies or [], user_agent=user_agent or "",
                            filename=filename or "", page_url=page_url or "", auth_user=auth_user, auth_pass=auth_pass)
        if size and size > 0:
            item.size = size
        item.media_alt = [a for a in (alt or []) if isinstance(a, dict) and str(a.get("url", "")).startswith("http")][:10]
        is_media = kind == "media" or (kind is None and media.is_media_url(url))
        if is_media:
            item.kind = M.KIND_MEDIA
            item.category = "Video"
            self._run_dialog(MediaDialog(self, item, None), item)
            return
        item.category = category_for(filename or urlparse(url).path)
        if self.settings.get("show_info_dialog") or force_dialog:
            self._run_dialog(DownloadInfoDialog(self, item, None), item)
        else:
            self.manager.add(item, start=True)
            self._started(item)

    def _run_dialog(self, dlg, item):
        dlg.setModal(False)
        dlg.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self._open_dialogs += 1

        def finished(code):
            self._open_dialogs -= 1
            if code and dlg.result_action:
                if dlg.result_action == "now":
                    self.manager.add(item, start=True)
                    self._started(item)
                else:
                    self.manager.add(item, start=False, queue_id=dlg.result_queue)
                    q = self.manager.queue(dlg.result_queue)
                    self.notify("Added to queue", f"{item.filename or item.media_title} → {q['name'] if q else 'queue'}")
            dlg.deleteLater()

        dlg.finished.connect(finished)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def _started(self, item):
        if self.settings.get("show_progress_dialog"):
            self.show_progress(item)
        if self.window.isVisible():
            self.window.select_item(item)

    def show_progress(self, item):
        d = self.progress_dialogs.get(item.id)
        if d is None:
            d = ProgressDialog(self, item)
            self.progress_dialogs[item.id] = d
        d.show()
        d.raise_()
        d.activateWindow()

    def on_progress_dialog_done(self, item, choice):
        # 0 show dialog (default handled by _completed), 1 open file, 2 nothing, 3 shut down
        item._dialog_choice = choice

    def batch(self, text=""):
        d = BatchDialog(self, self.window, text=text if isinstance(text, str) else "")
        if not (d.exec() and d.result_urls):
            return
        folder = d.folder.path() or self.settings.get("download_dir")
        qid = d.result_queue or "main"
        for url in d.result_urls:
            it = DownloadItem(url=url)
            it.category = category_for(urlparse(url).path)
            it.folder = os.path.join(folder, it.category) if d.use_cats.isChecked() else folder
            self.manager.add(it, start=False, queue_id=qid)
        if d.result_action == "now":
            self.manager.start_queue(qid)
        self.show_window()

    # ------------------------------------------------------ browser API
    def ping_info(self, touch=True):
        if touch:
            self._ext_last_seen = time.time()
        s = self.settings
        return {
            "ok": True,
            "app": APP_NAME,
            "version": __version__,
            "capture": bool(s.get("browser_capture")),
            "exts": s.get("capture_exts"),
            "excluded": s.get("excluded_sites"),
        }

    def on_download(self, data):
        self._ext_last_seen = time.time()
        self.invoke(self._handle_ext_download, data)
        return {"ok": True}

    def on_batch(self, data):
        self._ext_last_seen = time.time()
        self.invoke(self._handle_ext_batch, data)
        return {"ok": True}

    def _handle_ext_download(self, data):
        url = data.get("url") or ""
        k = data.get("kind")
        kind = "media" if k in ("media", "page", "stream") else ("http" if k == "file" else None)
        self.new_download(
            url,
            referer=data.get("referer") or data.get("pageUrl") or "",
            cookies=data.get("cookies") or [],
            user_agent=data.get("userAgent") or "",
            filename=data.get("filename") or "",
            page_url=data.get("pageUrl") or "",
            kind=kind,
            size=int(data.get("size") or -1),
            from_browser=data.get("source") != "clipboard",
            alt=data.get("alt") or [],
        )

    def _handle_ext_batch(self, data):
        links = data.get("links") or []
        if not links:
            return
        d = LinksDialog(self, links, None, title=data.get("title") or "Download links")
        self.show_window()
        if d.exec():
            for ln in d.selected():
                url = ln.get("url")
                it = DownloadItem(url=url, referer=data.get("referer") or data.get("pageUrl") or "",
                                  cookies=data.get("cookies") or [], user_agent=data.get("userAgent") or "")
                it.category = category_for(urlparse(url).path)
                folder = d.folder.path()
                it.folder = os.path.join(folder, it.category) if self.settings.get("category_subfolders") else folder
                self.manager.add(it, start=False, queue_id=d.result_queue or "main")
            if d.result_action == "now":
                self.manager.start_queue("main")

    def extension_status(self):
        if not self.server.httpd:
            return f"Browser link off (port {self.server.port} busy)"
        if time.time() - self._ext_last_seen < 120:
            return "● Browser extension connected"
        return "Browser extension: waiting"

    def server_status(self):
        if self.server.httpd:
            return f"Listening on 127.0.0.1:{self.server.port}"
        return f"Not running: {self.server.error}"

    def extension_help(self):
        folder = os.path.join(os.path.dirname(sys.executable), "extension")
        if not os.path.isdir(folder):
            folder = str(resource_path("extension"))
        msg = QMessageBox(self.window)
        msg.setWindowTitle("Install the browser extension")
        msg.setIcon(QMessageBox.Information)
        msg.setText("<b>Chrome, Edge, Brave, Opera</b><br>"
                    "1. Open <code>chrome://extensions</code> (Edge: <code>edge://extensions</code>)<br>"
                    "2. Turn on <b>Developer mode</b><br>"
                    "3. Click <b>Load unpacked</b> and choose the <b>chromium</b> folder<br><br>"
                    "<b>Firefox</b><br>Install the signed <code>.xpi</code> from the QDM release page, or for testing "
                    "open <code>about:debugging</code> → This Firefox → Load Temporary Add-on → <b>firefox/manifest.json</b>.")
        open_btn = msg.addButton("Open extension folder", QMessageBox.ActionRole)
        msg.addButton(QMessageBox.Close)
        msg.exec()
        if msg.clickedButton() is open_btn:
            from .ui.widgets import open_folder

            open_folder(str(folder))

    # -------------------------------------------------------- clipboard
    def _clipboard_changed(self):
        text = QGuiApplication.clipboard().text().strip()
        if text == self._last_clip:
            return
        self._last_clip = text
        if not self.settings.get("clipboard_monitor") or time.time() < self._ignore_clip_until:
            return
        if self.app.activeWindow() is not None:
            return  # copied inside QDM
        if not looks_like_url(text) or "\n" in text:
            return
        path = urlparse(text).path
        ext = file_ext(path)
        if ext and ext in (self.settings.get("capture_exts") or []):
            self.new_download(text)

    # ----------------------------------------------------------- actions
    def resume_selected(self):
        for it in self.window.selected():
            if it.status != M.COMPLETED:
                self.manager.start(it)

    def pause_selected(self):
        for it in self.window.selected():
            self.manager.pause(it)

    def pause_all(self):
        self.manager.pause_all()

    def resume_all(self):
        self.manager.resume_all()

    def delete_selected(self, with_file=False):
        sel = self.window.selected()
        if not sel:
            return
        names = "\n".join(f"• {i.filename or i.url}" for i in sel[:6]) + ("\n…" if len(sel) > 6 else "")
        q = "Delete these downloads and their files from your PC?" if with_file else "Remove these downloads from the list?"
        r = QMessageBox.question(self.window, APP_NAME, f"{q}\n\n{names}", QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
        if r != QMessageBox.Yes:
            return
        for it in sel:
            dlg = self.progress_dialogs.pop(it.id, None)
            if dlg:
                dlg.close()
            self.manager.remove(it, delete_file=with_file)

    def delete_completed(self):
        done = [i for i in self.manager.items if i.status == M.COMPLETED]
        if done and QMessageBox.question(self.window, APP_NAME, f"Remove {len(done)} completed downloads from the list?\n"
                                         "(The files stay on your PC.)") == QMessageBox.Yes:
            for it in done:
                self.manager.remove(it)

    def refresh_address(self, item):
        item.awaiting_refresh = True
        page = item.page_url or item.referer
        box = QMessageBox(self.window)
        box.setWindowTitle("Refresh download address")
        box.setIcon(QMessageBox.Information)
        box.setText("The link for this file may have expired.\n\n"
                    "Open the web page where you got it and click the download link again. QDM will catch the "
                    "new link and continue this download from where it stopped.")
        open_btn = box.addButton("Open the web page", QMessageBox.AcceptRole) if page else None
        manual = box.addButton("Enter new address…", QMessageBox.ActionRole)
        box.addButton(QMessageBox.Cancel)
        box.exec()
        clicked = box.clickedButton()
        if open_btn is not None and clicked is open_btn:
            webbrowser.open(page)
        elif clicked is manual:
            item.awaiting_refresh = False
            self.show_properties(item)
        elif clicked not in (open_btn, manual):
            item.awaiting_refresh = False

    def grabber(self, url=""):
        from .ui.tools_dialogs import GrabberDialog

        GrabberDialog(self, self.window, url=url if isinstance(url, str) else "").exec()

    def zip_preview(self, item, size=None):
        from .ui.tools_dialogs import ZipPreviewDialog

        ZipPreviewDialog(self, item, size or item.size, self.window).exec()

    def show_properties(self, item):
        PropertiesDialog(self, item, self.window).exec()

    def show_settings(self, page=0):
        from .ui.settings_dialog import SettingsDialog

        SettingsDialog(self, self.window, start_page=page if isinstance(page, int) else 0).exec()

    def show_queues(self):
        from .ui.queues_dialog import QueuesDialog

        QueuesDialog(self, self.window).exec()
        self.window._rebuild_sidebar()

    def queues_changed(self):
        self.window._rebuild_sidebar()

    def settings_changed(self, theme_changed=False, port_changed=False):
        self.manager.apply_speed_limit()
        if self.tray:
            self.tray_limit.blockSignals(True)
            self.tray_limit.setChecked(bool(self.settings.get("speed_limit_enabled")))
            self.tray_limit.blockSignals(False)
        self._sync_autostart()
        if port_changed:
            self.server.stop()
            if self.agent_mode:
                # the agent listens on the old port: write the new one, restart the agent
                self._write_agent_state()
                agentlink.exit_agent()
                time.sleep(0.5)
                agentlink.start()
            self.server = ApiServer(self, self._api_port())
            self.server.start()
        self._write_agent_state()
        if theme_changed:
            QTimer.singleShot(0, self._rebuild_ui)

    def set_theme(self, key):
        if key == self.settings.get("theme"):
            return
        self.settings.set("theme", key)
        self.settings.save()
        QTimer.singleShot(0, self._rebuild_ui)

    def _rebuild_ui(self):
        theme.set_theme(self.settings.get("theme"))
        icons.clear_cache()
        theme.apply(self.app)
        old = self.window
        old.save_state()
        visible = old.isVisible()
        old.detach()
        new = MainWindow(self)
        self.window = new
        old.hide()
        old.deleteLater()
        if visible:
            new.show()

    def import_links(self):
        path, _ = QFileDialog.getOpenFileName(self.window, "Import links", "", "Text files (*.txt);;All files (*)")
        if path:
            with open(path, encoding="utf-8", errors="replace") as f:
                self.batch(text=f.read())

    def export_links(self):
        path, _ = QFileDialog.getSaveFileName(self.window, "Export download list", "fastdm-links.txt", "Text files (*.txt)")
        if path:
            with open(path, "w", encoding="utf-8") as f:
                f.write("\n".join(i.url for i in self.manager.items) + "\n")
            self.notify("Exported", f"{len(self.manager.items)} links saved")

    # ------------------------------------------------------------ events
    def _completed(self, item):
        choice = getattr(item, "_dialog_choice", 0)
        if self.settings.get("play_sound"):
            self._play_sound()
        if choice == 1:
            from .ui.widgets import open_file

            open_file(item.filepath)
        elif choice == 3:
            self._after_action("shutdown")
        elif choice == 0:
            notice = self.settings.get("done_notice") or "box"
            if notice == "box" and not item.queue:
                self.show_complete_box(item)
            elif notice in ("corner", "box"):  # queued downloads get the small one, not a pile of boxes
                self.notify("Download complete", item.filename or item.media_title or "")

    def show_complete_box(self, item, modal=False):
        d = CompleteDialog(self, item)
        if modal:  # e.g. the test button inside the (modal) Settings window
            d.setWindowModality(Qt.ApplicationModal)
        self._complete_dialogs.append(d)
        d.destroyed.connect(lambda *_: self._complete_dialogs.remove(d) if d in self._complete_dialogs else None)
        d.show()
        scr = (self.app.primaryScreen().availableGeometry() if self.app.primaryScreen() else None)
        if scr:
            d.adjustSize()
            d.move(scr.center().x() - d.width() // 2, scr.center().y() - d.height() // 2)
        d.raise_()
        d.activateWindow()

    def _failed(self, item):
        self.notify("Download failed", f"{item.filename or item.url}\n{item.error}")

    def _queue_done(self, q):
        self.notify("Queue finished", f"All downloads in '{q['name']}' are done.")
        after = (q.get("schedule") or {}).get("after", "none")
        if after != "none":
            self._after_action(after)

    def _after_action(self, action):
        labels = {"exit": "Exiting QDM", "sleep": "Going to sleep", "hibernate": "Hibernating",
                  "shutdown": "Shutting down"}
        d = CountdownDialog(labels.get(action, action), 60 if action != "exit" else 10)
        if not d.exec():
            return
        if action == "exit":
            self.quit(force=True)
            return
        if not IS_WINDOWS:
            return
        self.manager.save(force=True)
        if action == "shutdown":
            subprocess.Popen(["shutdown", "/s", "/t", "5"])
        elif action == "sleep":
            subprocess.Popen(["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"])
        elif action == "hibernate":
            subprocess.Popen(["shutdown", "/h"])

    def _play_sound(self):
        if IS_WINDOWS:
            try:
                import winsound

                wav = resource_path("assets/complete.wav")
                if wav.exists():
                    winsound.PlaySound(str(wav), winsound.SND_FILENAME | winsound.SND_ASYNC)
                else:
                    winsound.MessageBeep(winsound.MB_ICONASTERISK)
                return
            except Exception:
                pass
        QApplication.beep()

    # ----------------------------------------------------------- updates
    def _startup_checks(self):
        s = self.settings
        if s.get("check_app_updates"):
            self.check_updates(manual=False)
        if s.get("auto_update_ytdlp") and time.time() - float(s.get("last_ytdlp_update") or 0) > 86400:
            if media.ytdlp_cmd():
                s.set("last_ytdlp_update", time.time())
                s.save()
                run_bg(media.update_ytdlp, lambda *_: None, s)

    def _periodic_update_check(self):
        if self.settings.get("check_app_updates") and not self._update_dialog_open:
            self.check_updates(manual=False)

    def check_updates(self, manual=False):
        from . import updater

        def done(info, err):
            if err:
                if manual:
                    QMessageBox.warning(self.window, APP_NAME, i18n.tr("Could not reach GitHub to check for updates. Please try again later.")
                                        + f"\n\n({err})")
                return
            if info:
                if self._update_dialog_open:
                    return
                if not manual and info.get("version") == self._skipped_update:
                    return
                self._update_dialog_open = True
                try:
                    if not self.window.isVisible():
                        self.notify("QDM update available", f"Version {info.get('version')} is ready to install.")
                    if not UpdateDialog(self, info, self.window).exec():
                        self._skipped_update = info.get("version")
                finally:
                    self._update_dialog_open = False
            elif manual:
                QMessageBox.information(self.window, APP_NAME, f"You have the latest version ({__version__}).")

        run_bg(updater.check, done)

    def _sync_autostart(self):
        if not IS_WINDOWS:
            return
        try:
            import winreg

            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0,
                                 winreg.KEY_SET_VALUE | winreg.KEY_QUERY_VALUE)
            try:  # entry from when the app was called FastDM
                winreg.DeleteValue(key, LEGACY_NAME)
            except FileNotFoundError:
                pass
            if self.settings.get("start_with_windows") and getattr(sys, "frozen", False):
                agent = agentlink.agent_exe()
                cmd = f'"{agent}"' if agent else f'"{sys.executable}" --minimized'  # the tiny agent if we have it
                winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, cmd)
            else:
                try:
                    winreg.DeleteValue(key, APP_NAME)
                except FileNotFoundError:
                    pass
            winreg.CloseKey(key)
        except Exception:
            log.exception("autostart registry failed")

    # -------------------------------------------------------------- quit
    def handle_message(self, msg: str):
        """Message from a second QDM instance."""
        msg = (msg or "").strip()
        if msg == "noop":
            return
        if msg == "addurl":
            self.show_window()
            QTimer.singleShot(0, self.add_url)
            return
        if msg == "quit":
            self.quit(force=True)
            return
        if msg and looks_like_url(msg):
            self.new_download(msg)
        else:
            self.show_window()

    def quit(self, force=False, exit_agent=False):
        active = self.manager.active_count()
        if active and not force:
            return
        if active and self.window.isVisible():
            r = QMessageBox.question(self.window, APP_NAME,
                                     f"{active} download(s) are running. They will be paused and can be resumed later.\n\nExit QDM?")
            if r != QMessageBox.Yes:
                return
        if exit_agent and self.agent_mode:
            agentlink.exit_agent()  # "Exit" means the tray icon goes away too
        self.quitting = True
        self.timer.stop()
        self._awake_on = False
        try:
            if sys.platform.startswith("win"):
                import ctypes

                ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
        except Exception:
            pass
        try:
            self.window.save_state()
            self.settings.save()
        except Exception:
            pass
        self.manager.shutdown()
        try:
            self._write_agent_state()
        except Exception:
            pass
        self.server.stop()
        if self.tray:
            self.tray.hide()
        self.app.quit()
