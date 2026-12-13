"""FastDM entry point."""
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
    minimized = "--minimized" in args
    url = next((a for a in args if a.startswith(("http://", "https://", "ftp://"))), "")

    if sys.platform.startswith("win"):
        try:
            import ctypes

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(f"FastDM.DownloadManager.{__version__.split('.')[0]}")
        except Exception:
            pass

    from PySide6.QtCore import Qt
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
    key = f"FastDM-{os.environ.get('USERNAME') or os.environ.get('USER') or 'user'}"
    sock = QLocalSocket()
    sock.connectToServer(key)
    if sock.waitForConnected(400):
        sock.write((url or "show").encode("utf-8"))
        sock.flush()
        sock.waitForBytesWritten(1000)
        sock.disconnectFromServer()
        return 0

    setup_logging()
    log = logging.getLogger("fastdm")
    log.info("FastDM %s starting", __version__)

    from fastdm.app import Controller

    ctl = Controller(app, start_hidden=minimized)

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

    def excepthook(t, v, tb):
        log.error("Unhandled error", exc_info=(t, v, tb))

    sys.excepthook = excepthook
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
