"""Settings window."""
from __future__ import annotations

import sys

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QMessageBox,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .. import APP_NAME, __version__, i18n, media
from ..config import CATEGORY_ORDER, DEFAULT_CAPTURE_EXTS, DATA_DIR
from ..secure import protect, unprotect
from . import icons, theme
from .base import BaseDialog
from .bg import run_bg
from .dialogs import FolderPicker
from .widgets import button, label

PAGES = [
    ("General", "mdi6.cog-outline"),
    ("Connection", "mdi6.speedometer"),
    ("Save to", "mdi6.folder-outline"),
    ("Browser", "mdi6.puzzle-outline"),
    ("Video", "mdi6.youtube"),
    ("Proxy", "mdi6.web"),
    ("Site logins", "mdi6.key-outline"),
    ("Notifications", "mdi6.bell-outline"),
    ("Security", "mdi6.shield-check-outline"),
    ("About", "mdi6.information-outline"),
]


def page(title, subtitle=""):
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(24, 6, 8, 6)
    lay.setSpacing(12)
    lay.addWidget(label(title, "H2"))
    if subtitle:
        lay.addWidget(label(subtitle, "Muted", wrap=True))
    form = QFormLayout()
    form.setHorizontalSpacing(16)
    form.setVerticalSpacing(12)
    form.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    lay.addLayout(form)
    return w, lay, form


class SettingsDialog(BaseDialog):
    def __init__(self, ctl, parent=None, start_page=0):
        super().__init__(parent, "", None, "", 860)
        self.setWindowTitle("Settings – QDM")
        self.setMinimumHeight(580)
        self.ctl = ctl
        s = ctl.settings
        self.s = s
        row = QHBoxLayout()
        row.setSpacing(0)
        self.nav = QListWidget()
        self.nav.setObjectName("NavList")
        self.nav.setFixedWidth(196)
        self.nav.setIconSize(QSize(18, 18))
        for name, ic in PAGES:
            li = QListWidgetItem(icons.icon(ic, theme.c("muted")), name)
            li.setSizeHint(QSize(0, 38))
            self.nav.addItem(li)
        row.addWidget(self.nav)
        self.stack = QStackedWidget()
        row.addWidget(self.stack, 1)
        self.body.addLayout(row, 1)
        self.nav.currentRowChanged.connect(self.stack.setCurrentIndex)

        # General
        w, lay, f = page("General")
        self.start_win = QCheckBox("Start QDM (in the tray) when Windows starts")
        self.start_win.setChecked(bool(s.get("start_with_windows")))
        self.start_win.setEnabled(sys.platform.startswith("win"))
        self.tray = QCheckBox("Keep running in the tray when the window is closed")
        self.tray.setChecked(bool(s.get("minimize_to_tray")))
        self.clip = QCheckBox("Watch the clipboard for download links")
        self.clip.setChecked(bool(s.get("clipboard_monitor")))
        self.awake = QCheckBox("Keep the PC awake while something is downloading (it can sleep again when downloads finish)")
        self.awake.setChecked(bool(s.get("keep_awake")))
        self.theme = QComboBox()
        for key, (name, _pal) in theme.THEMES.items():
            self.theme.addItem(name, key)
        idx = self.theme.findData(s.get("theme") or "dark")
        self.theme.setCurrentIndex(max(0, idx))
        self.dup = QComboBox()
        self.dup.addItems(["Ask / keep both (rename new file)", "Always rename new file", "Overwrite existing file"])
        self.dup.setCurrentIndex({"ask": 0, "rename": 1, "overwrite": 2}.get(s.get("duplicate_action"), 0))
        self.updates = QCheckBox("Check for QDM updates automatically")
        self.updates.setChecked(bool(s.get("check_app_updates")))
        for cb in (self.start_win, self.tray, self.clip, self.awake, self.updates):
            f.addRow(cb)
        self.lang = QComboBox()
        for code, name in i18n.available():
            self.lang.addItem(name, code)
        self.lang.setCurrentIndex(max(0, self.lang.findData(s.get("language") or "en")))
        lrow = QHBoxLayout()
        lrow.addWidget(self.lang, 1)
        lrow.addWidget(button("Add a language…", "mdi6.translate", slot=self._add_language))
        f.addRow(label("Language", "Muted"), lrow)
        f.addRow(label("Theme", "Muted"), self.theme)
        f.addRow(label("If file exists", "Muted"), self.dup)
        lay.addStretch()
        self.stack.addWidget(w)

        # Connection
        w, lay, f = page("Connection", "More connections usually means faster downloads. IDM uses 8 by default.")
        self.conn = QSpinBox()
        self.conn.setRange(1, 32)
        self.conn.setValue(int(s.get("connections")))
        self.retries = QSpinBox()
        self.retries.setRange(0, 999)
        self.retries.setValue(int(s.get("max_retries")))
        self.timeout = QSpinBox()
        self.timeout.setRange(5, 300)
        self.timeout.setSuffix(" sec")
        self.timeout.setValue(int(s.get("timeout")))
        self.limit_on = QCheckBox("Limit total download speed")
        self.limit_on.setChecked(bool(s.get("speed_limit_enabled")))
        self.limit = QSpinBox()
        self.limit.setRange(10, 10_000_000)
        self.limit.setSuffix(" KB/s")
        self.limit.setValue(int(s.get("speed_limit_kbps") or 1024))
        self.ua = QLineEdit(s.get("user_agent") or "")
        self.ua.setPlaceholderText("Default (browser's user agent when sent by the extension)")
        f.addRow(label("Connections per download", "Muted"), self.conn)
        f.addRow(label("Retries on error", "Muted"), self.retries)
        f.addRow(label("Connection timeout", "Muted"), self.timeout)
        f.addRow(self.limit_on, self.limit)
        f.addRow(label("User agent", "Muted"), self.ua)
        lay.addStretch()
        self.stack.addWidget(w)

        # Save to
        w, lay, f = page("Save to", "Downloads are sorted into a folder for each category, like IDM.")
        self.base = FolderPicker(s.get("download_dir"))
        self.subs = QCheckBox("Use a sub-folder for each category (Video, Music, Compressed …)")
        self.subs.setChecked(bool(s.get("category_subfolders")))
        f.addRow(label("Main folder", "Muted"), self.base)
        f.addRow(self.subs)
        self.cat_pickers = {}
        dirs = s.get("category_dirs") or {}
        for cat in CATEGORY_ORDER:
            fp = FolderPicker(dirs.get(cat, ""))
            fp.edit.setPlaceholderText("Automatic")
            self.cat_pickers[cat] = fp
            f.addRow(label(cat, "Muted"), fp)
        lay.addStretch()
        self.stack.addWidget(self._scroll(w))

        # Browser
        w, lay, f = page("Browser integration",
                         "Install the QDM extension in Chrome, Edge, Brave, Opera or Firefox to catch downloads "
                         "automatically. Hold Alt while clicking a link to let the browser download it instead.")
        self.capture = QCheckBox("Take over downloads from the browser")
        self.capture.setChecked(bool(s.get("browser_capture")))
        f.addRow(self.capture)
        self.exts = QPlainTextEdit(" ".join(s.get("capture_exts") or DEFAULT_CAPTURE_EXTS))
        self.exts.setMaximumHeight(110)
        f.addRow(label("File types", "Muted"), self.exts)
        reset = button("Reset to defaults", obj="Link", slot=lambda: self.exts.setPlainText(" ".join(DEFAULT_CAPTURE_EXTS)))
        f.addRow("", reset)
        self.excl = QPlainTextEdit("\n".join(s.get("excluded_sites") or []))
        self.excl.setPlaceholderText("example.com\nmail.google.com")
        self.excl.setMaximumHeight(90)
        f.addRow(label("Never capture from", "Muted"), self.excl)
        self.port = QSpinBox()
        self.port.setRange(1024, 65535)
        self.port.setValue(int(s.get("server_port")))
        f.addRow(label("Extension port", "Muted"), self.port)
        self.show_info = QCheckBox("Show the 'Download file info' window before starting")
        self.show_info.setChecked(bool(s.get("show_info_dialog")))
        f.addRow(self.show_info)
        st = ctl.server_status()
        f.addRow(label("Status", "Muted"), label(st, "Success" if "Listening" in st else "Error"))
        lay.addStretch()
        self.stack.addWidget(self._scroll(w))

        # Video
        w, lay, f = page("Video downloads", "YouTube, Facebook, Instagram, TikTok, X, Vimeo and 1000+ sites, plus "
                                            "HLS (m3u8) streams. Powered by yt-dlp, which updates itself.")
        self.vq = QComboBox()
        qualities = [("best", "Best available"), ("h2160", "2160p 4K"), ("h1440", "1440p"), ("h1080", "1080p"),
                     ("h720", "720p"), ("h480", "480p"), ("h360", "360p"), ("mp3", "Audio MP3")]
        for k, t in qualities:
            self.vq.addItem(t, k)
        idx = next((i for i, (k, _) in enumerate(qualities) if k == s.get("video_default_quality")), 0)
        self.vq.setCurrentIndex(idx)
        self.vc = QComboBox()
        self.vc.addItems(["mp4", "mkv", "webm"])
        self.vc.setCurrentText(s.get("video_container") or "mp4")
        self.auto_yt = QCheckBox("Keep yt-dlp up to date automatically")
        self.auto_yt.setChecked(bool(s.get("auto_update_ytdlp")))
        f.addRow(label("Default quality", "Muted"), self.vq)
        f.addRow(label("Video format", "Muted"), self.vc)
        f.addRow(self.auto_yt)
        hb = QHBoxLayout()
        self.yt_ver = label("yt-dlp: checking…", "Muted")
        hb.addWidget(self.yt_ver)
        hb.addStretch()
        self.yt_btn = button("Update now", "mdi6.update", slot=self._update_ytdlp)
        hb.addWidget(self.yt_btn)
        f.addRow(hb)
        run_bg(media.ytdlp_version, lambda v, e: self.yt_ver.setText(f"yt-dlp version: {v if not e else 'unknown'}"))
        lay.addStretch()
        self.stack.addWidget(w)

        # Proxy
        w, lay, f = page("Proxy")
        self.pmode = QComboBox()
        self.pmode.addItems(["No proxy", "Use system proxy", "Manual proxy"])
        self.pmode.setCurrentIndex({"none": 0, "system": 1, "manual": 2}.get(s.get("proxy_mode"), 1))
        self.ptype = QComboBox()
        self.ptype.addItems(["HTTP", "SOCKS5"])
        self.ptype.setCurrentIndex(1 if s.get("proxy_type") == "socks5" else 0)
        self.phost = QLineEdit(s.get("proxy_host") or "")
        self.pport = QSpinBox()
        self.pport.setRange(1, 65535)
        self.pport.setValue(int(s.get("proxy_port") or 8080))
        self.puser = QLineEdit(s.get("proxy_user") or "")
        self.ppass = QLineEdit(unprotect(s.get("proxy_pass") or ""))
        self.ppass.setEchoMode(QLineEdit.Password)
        f.addRow(label("Mode", "Muted"), self.pmode)
        f.addRow(label("Type", "Muted"), self.ptype)
        f.addRow(label("Host", "Muted"), self.phost)
        f.addRow(label("Port", "Muted"), self.pport)
        f.addRow(label("Username", "Muted"), self.puser)
        f.addRow(label("Password", "Muted"), self.ppass)
        self.pmode.currentIndexChanged.connect(self._proxy_enable)
        self._proxy_enable()
        lay.addStretch()
        self.stack.addWidget(w)

        # Logins
        w, lay, f = page("Site logins", "QDM uses these when a site asks for a username and password. "
                                        "Passwords are encrypted with your Windows account.")
        self.logins = QTreeWidget()
        self.logins.setHeaderLabels(["Site", "Username", "Password"])
        self.logins.setRootIsDecorated(False)
        self.logins.header().setSectionResizeMode(QHeaderView.Stretch)
        self.logins.setUniformRowHeights(True)
        self.logins.itemDoubleClicked.connect(lambda row, _c: self._edit_login(row))
        for e in s.get("logins") or []:
            self._add_login_row(e.get("site", ""), e.get("user", ""), unprotect(e.get("password", "")))
        lay.addWidget(self.logins, 1)
        hb = QHBoxLayout()
        hb.addWidget(button("Add", "mdi6.plus", slot=lambda: self._edit_login(None)))
        hb.addWidget(button("Edit", "mdi6.pencil-outline", slot=lambda: self._edit_login(self.logins.currentItem())))
        hb.addWidget(button("Remove", "mdi6.delete-outline", slot=self._remove_login))
        hb.addStretch()
        lay.addLayout(hb)
        self.stack.addWidget(w)

        # Notifications
        w, lay, f = page("Notifications")
        self.n_prog = QCheckBox("Show the progress window when a download starts")
        self.n_prog.setChecked(bool(s.get("show_progress_dialog")))
        self.n_notice = QComboBox()
        for key, text in self.ctl.NOTICES:
            self.n_notice.addItem(text, key)
        self.n_notice.setCurrentIndex(max(0, self.n_notice.findData(s.get("done_notice") or "box")))
        self.n_sound = QCheckBox("Play a sound when a download finishes")
        self.n_sound.setChecked(bool(s.get("play_sound")))
        f.addRow(self.n_prog)
        f.addRow(label("When a download finishes", "Muted"), self.n_notice)
        f.addRow(self.n_sound)
        tb = QHBoxLayout()
        tb.addWidget(button("Test notification", "mdi6.bell-ring-outline", slot=lambda: self.ctl.notify(
            "Download complete", "This is how QDM tells you a download is done.")))
        tb.addWidget(button("Test 'complete' box", "mdi6.check-circle-outline", slot=self._test_box))
        tb.addStretch()
        f.addRow(tb)
        f.addRow(label("No corner notification? In Windows Settings → System → Notifications, make sure "
                       "notifications are on for QDM and Do not disturb / Focus is off.", "Muted", wrap=True))
        lay.addStretch()
        self.stack.addWidget(w)

        # Security
        w, lay, f = page("Security", "Scan every finished download for viruses.")
        self.scan = QCheckBox("Scan downloaded files")
        self.scan.setChecked(bool(s.get("virus_scan")))
        self.scanner = QLineEdit(s.get("virus_scanner") or "")
        self.scanner.setPlaceholderText("Windows Defender (default)")
        pick = button("", "mdi6.folder-open-outline", slot=self._pick_scanner)
        pick.setFixedWidth(40)
        hb = QHBoxLayout()
        hb.addWidget(self.scanner, 1)
        hb.addWidget(pick)
        self.scan_args = QLineEdit(s.get("virus_scanner_args") or "")
        self.scan_args.setPlaceholderText('"%1"   (%1 = file path)')
        f.addRow(self.scan)
        f.addRow(label("Scanner program", "Muted"), hb)
        f.addRow(label("Arguments", "Muted"), self.scan_args)
        lay.addStretch()
        self.stack.addWidget(w)

        # About
        w, lay, f = page("About")
        top = QHBoxLayout()
        lg = label()
        lg.setPixmap(icons.logo_pixmap(72))
        top.addWidget(lg)
        tv = QVBoxLayout()
        tv.addWidget(label(APP_NAME, "H1"))
        tv.addWidget(label(f"Version {__version__}", "Muted"))
        tv.addWidget(label("Fast, multi-connection download manager with browser integration.", "Muted", wrap=True))
        top.addLayout(tv, 1)
        lay.addLayout(top)
        hb = QHBoxLayout()
        hb.addWidget(button("Check for updates", "mdi6.update", slot=lambda: ctl.check_updates(manual=True)))
        hb.addWidget(button("Open data folder", "mdi6.folder-outline",
                            slot=lambda: __import__("fastdm.ui.widgets", fromlist=["x"]).open_folder(str(DATA_DIR))))
        hb.addStretch()
        lay.addLayout(hb)
        lay.addStretch()
        self.stack.addWidget(w)

        self.buttons.addStretch()
        self.buttons.addWidget(button("Cancel", slot=self.reject))
        self.buttons.addWidget(button("Save", "mdi6.check", "Primary", slot=self._save))
        self.nav.setCurrentRow(start_page)

    def _scroll(self, w):
        sa = QScrollArea()
        sa.setWidget(w)
        sa.setWidgetResizable(True)
        sa.setFrameShape(QScrollArea.NoFrame)
        sa.setStyleSheet("QScrollArea { background: transparent; } QScrollArea > QWidget > QWidget { background: transparent; }")
        return sa

    def _proxy_enable(self):
        on = self.pmode.currentIndex() == 2
        for w in (self.ptype, self.phost, self.pport, self.puser, self.ppass):
            w.setEnabled(on)

    def _add_login_row(self, site, user, pw):
        row = QTreeWidgetItem([site, user, "•" * min(len(pw), 12) if pw else ""])
        row.setData(2, Qt.UserRole, pw)
        for c in range(3):
            row.setSizeHint(c, QSize(0, 38))
        self.logins.addTopLevelItem(row)
        return row

    def _edit_login(self, row):
        dlg = LoginDialog(self, row.text(0) if row else "", row.text(1) if row else "",
                          (row.data(2, Qt.UserRole) or "") if row else "")
        if not dlg.exec():
            return
        site, user, pw = dlg.values()
        if not site:
            return
        if row is None:
            row = self._add_login_row(site, user, pw)
        else:
            row.setText(0, site)
            row.setText(1, user)
            row.setText(2, "•" * min(len(pw), 12) if pw else "")
            row.setData(2, Qt.UserRole, pw)
        self.logins.setCurrentItem(row)

    def _remove_login(self):
        for row in self.logins.selectedItems():
            self.logins.takeTopLevelItem(self.logins.indexOfTopLevelItem(row))

    def _test_box(self):
        from ..models import DownloadItem

        it = DownloadItem(url="https://example.com/sample.zip", filename="sample.zip")
        it.size = 12_345_678
        it.category = "Compressed"
        it.folder = self.ctl.settings.folder_for_category("Compressed")
        self.ctl.show_complete_box(it, modal=True)

    def _add_language(self):
        from .widgets import open_folder

        path = i18n.write_template()
        QMessageBox.information(self, "Add a language…",
                                "To add a language, fill in the template file and save it as a new file in this folder.")
        open_folder(str(path))

    def _pick_scanner(self):
        p, _ = QFileDialog.getOpenFileName(self, "Choose virus scanner", "", "Programs (*.exe);;All files (*)")
        if p:
            self.scanner.setText(p)

    def _update_ytdlp(self):
        self.yt_btn.setEnabled(False)
        self.yt_ver.setText("Updating yt-dlp…")

        def done(out, err):
            self.yt_btn.setEnabled(True)
            v = media.ytdlp_version()
            self.yt_ver.setText(f"yt-dlp version: {v}")

        run_bg(media.update_ytdlp, done, self.s)

    def _save(self):
        s = self.s
        old_theme = s.get("theme")
        old_port = s.get("server_port")
        s.set("start_with_windows", self.start_win.isChecked())
        s.set("minimize_to_tray", self.tray.isChecked())
        s.set("clipboard_monitor", self.clip.isChecked())
        self.ctl.set_keep_awake(self.awake.isChecked())
        s.set("theme", self.theme.currentData() or "dark")
        s.set("duplicate_action", ["ask", "rename", "overwrite"][self.dup.currentIndex()])
        s.set("check_app_updates", self.updates.isChecked())
        s.set("connections", self.conn.value())
        s.set("max_retries", self.retries.value())
        s.set("timeout", self.timeout.value())
        s.set("speed_limit_enabled", self.limit_on.isChecked())
        s.set("speed_limit_kbps", self.limit.value())
        s.set("user_agent", self.ua.text().strip())
        s.set("download_dir", self.base.path() or s.get("download_dir"))
        s.set("category_subfolders", self.subs.isChecked())
        s.set("category_dirs", {c: fp.path() for c, fp in self.cat_pickers.items() if fp.path()})
        s.set("browser_capture", self.capture.isChecked())
        exts = sorted({e.strip(" .").lower() for e in self.exts.toPlainText().replace(",", " ").split() if e.strip(" .")})
        s.set("capture_exts", exts)
        s.set("excluded_sites", [x.strip() for x in self.excl.toPlainText().splitlines() if x.strip()])
        s.set("server_port", self.port.value())
        s.set("show_info_dialog", self.show_info.isChecked())
        s.set("video_default_quality", self.vq.currentData())
        s.set("video_container", self.vc.currentText())
        s.set("auto_update_ytdlp", self.auto_yt.isChecked())
        s.set("proxy_mode", ["none", "system", "manual"][self.pmode.currentIndex()])
        s.set("proxy_type", "socks5" if self.ptype.currentIndex() == 1 else "http")
        s.set("proxy_host", self.phost.text().strip())
        s.set("proxy_port", self.pport.value())
        s.set("proxy_user", self.puser.text())
        s.set("proxy_pass", protect(self.ppass.text()))
        logins = []
        for i in range(self.logins.topLevelItemCount()):
            row = self.logins.topLevelItem(i)
            pw = row.data(2, Qt.UserRole) or ""
            if row.text(0).strip():
                logins.append({"site": row.text(0).strip(), "user": row.text(1), "password": protect(pw)})
        s.set("logins", logins)
        s.set("show_progress_dialog", self.n_prog.isChecked())
        s.set("done_notice", self.n_notice.currentData() or "box")
        s.set("play_sound", self.n_sound.isChecked())
        s.set("virus_scan", self.scan.isChecked())
        s.set("virus_scanner", self.scanner.text().strip())
        s.set("virus_scanner_args", self.scan_args.text().strip())
        s.save()
        new_lang = self.lang.currentData() or "en"
        lang_changed = new_lang != i18n.current()
        if lang_changed:
            s.set("language", new_lang)
            i18n.set_language(new_lang)
            self.ctl._make_tray_menu_again()
        self.ctl.settings_changed(theme_changed=old_theme != s.get("theme") or lang_changed,
                                  port_changed=old_port != s.get("server_port"))
        self.accept()


class LoginDialog(BaseDialog):
    """Add or edit one saved site login, with normal-size fields."""

    def __init__(self, parent, site="", user="", pw=""):
        super().__init__(parent, "Site login", "mdi6.key-outline",
                         "QDM sends this username and password when the site asks for them.", 520)
        form = QFormLayout()
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(12)
        self.site = QLineEdit(site)
        self.site.setPlaceholderText("example.com")
        self.user = QLineEdit(user)
        self.user.setPlaceholderText("Username or email")
        self.pw = QLineEdit(pw)
        self.pw.setEchoMode(QLineEdit.Password)
        self.pw.setPlaceholderText("Password")
        show = QCheckBox("Show password")
        show.toggled.connect(lambda on: self.pw.setEchoMode(QLineEdit.Normal if on else QLineEdit.Password))
        for w in (self.site, self.user, self.pw):
            w.setMinimumHeight(38)
        form.addRow(label("Site", "Muted"), self.site)
        form.addRow(label("Username", "Muted"), self.user)
        form.addRow(label("Password", "Muted"), self.pw)
        form.addRow("", show)
        self.body.addLayout(form)
        self.buttons.addStretch()
        self.buttons.addWidget(button("Cancel", slot=self.reject))
        self.buttons.addWidget(button("Save", "mdi6.check", "Primary", slot=self.accept))
        self.site.setFocus()

    def values(self):
        site = self.site.text().strip()
        for pre in ("https://", "http://"):
            if site.lower().startswith(pre):
                site = site[len(pre):]
        return site.split("/")[0], self.user.text().strip(), self.pw.text()
