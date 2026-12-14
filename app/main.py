"""QDM entry point."""
from __future__ import annotations

import logging
import logging.handlers
import os
import sys


def setup_logging():
    from fastdm.config import LOG_FILE

    handler = logging.handlers.RotatingFileHandler(LOG_FILE, maxBytes=1_000_000, backupCount=2, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(handler)
    if not getattr(sys, "frozen", False):
        root.addHandler(logging.StreamHandler())


def main():
    from fastdm import APP_NAME, __version__

    args = [a for a in sys.argv[1:]]
    if "--selftest" in args:
        return selftest()
    from fastdm import nativehost

    if nativehost.is_host_launch(args):
        return nativehost.run_host()
    minimized = "--minimized" in args
    url = next((a for a in args if a.startswith(("http://", "https://", "ftp://"))), "")

    if sys.platform.startswith("win"):
        try:
            import ctypes

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(f"QDM.DownloadManager.{__version__.split('.')[0]}")
        except Exception:
            pass

    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtNetwork import QLocalServer, QLocalSocket
    from PySide6.QtWidgets import QApplication

    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setOrganizationName(APP_NAME)
    app.setQuitOnLastWindowClosed(False)
    app.setStyle("Fusion")

    # single instance: hand the URL to the running copy
    key = f"QDM-{os.environ.get('USERNAME') or os.environ.get('USER') or 'user'}"
    sock = QLocalSocket()
    sock.connectToServer(key)
    if sock.waitForConnected(400):
        quiet = "--from-browser" in args or "--from-agent" in args
        msg = url or ("addurl" if "--add-url" in args else ("noop" if quiet else "show"))
        sock.write(msg.encode("utf-8"))
        sock.flush()
        sock.waitForBytesWritten(1000)
        sock.disconnectFromServer()
        return 0

    setup_logging()
    log = logging.getLogger("fastdm")
    log.info("QDM %s starting", __version__)

    from fastdm.app import Controller

    ctl = Controller(app, start_hidden=minimized, from_agent="--from-agent" in args)
    nativehost.register()

    QLocalServer.removeServer(key)
    server = QLocalServer()
    server.listen(key)

    def on_conn():
        c = server.nextPendingConnection()
        if not c:
            return

        def read():
            ctl.handle_message(bytes(c.readAll()).decode("utf-8", "replace"))

        c.readyRead.connect(read)

    server.newConnection.connect(on_conn)
    if url:
        ctl.new_download(url)
    if "--add-url" in args:
        QTimer.singleShot(300, ctl.add_url)

    def excepthook(t, v, tb):
        log.error("Unhandled error", exc_info=(t, v, tb))

    sys.excepthook = excepthook
    return app.exec()


def selftest():
    """Used by the build pipeline: start the whole UI off-screen and exit."""
    import tempfile

    if not sys.platform.startswith("win"):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ["FASTDM_DATA_DIR"] = tempfile.mkdtemp()
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    app = QApplication(sys.argv)
    from fastdm.app import Controller
    from fastdm.config import Settings
    from fastdm.ui import dialogs, queues_dialog, settings_dialog  # noqa: F401

    s = Settings()
    s["check_app_updates"] = False
    s["server_port"] = 9699
    s.save()
    ctl = Controller(app, use_agent=False)  # the self-test must not leave a background agent running
    ctl.show_window()
    result = {"ok": False}

    def finish():
        from fastdm.ui.settings_dialog import SettingsDialog
        from fastdm.ui.queues_dialog import QueuesDialog

        SettingsDialog(ctl).close()
        QueuesDialog(ctl).close()
        result["ok"] = ctl.window.isVisible()
        ctl.quit(force=True)

    QTimer.singleShot(1500, finish)
    app.exec()
    print("SELFTEST", "OK" if result["ok"] else "FAILED")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
