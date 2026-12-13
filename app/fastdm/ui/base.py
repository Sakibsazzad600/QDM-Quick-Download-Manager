"""Base dialog with consistent header/padding and dark title bar on Windows."""
from __future__ import annotations

import sys

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from . import icons, theme
from .widgets import label


def set_dark_titlebar(widget: QWidget):
    if not sys.platform.startswith("win"):
        return
    try:
        import ctypes

        hwnd = int(widget.winId())
        val = ctypes.c_int(1 if theme.current["name"] == "dark" else 0)
        for attr in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE (new, old)
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(val), ctypes.sizeof(val)) == 0:
                break
        # Windows 11: rounded corners + mica-like caption colour
        cap = ctypes.c_int(int(theme.c("surface").lstrip("#")[4:6] + theme.c("surface").lstrip("#")[2:4] + theme.c("surface").lstrip("#")[0:2], 16))
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(cap), ctypes.sizeof(cap))
    except Exception:
        pass


class IconBadge(QLabel):
    def __init__(self, icon_name, color_key="accent", size=38):
        super().__init__()
        col = theme.c(color_key)
        self.setFixedSize(size, size)
        self.setAlignment(Qt.AlignCenter)
        self.setPixmap(icons.icon(icon_name, col).pixmap(QSize(int(size * 0.55), int(size * 0.55))))
        self.setStyleSheet(
            f"background: rgba({int(col[1:3], 16)},{int(col[3:5], 16)},{int(col[5:7], 16)},0.14); border-radius: {size // 3}px;")


class BaseDialog(QDialog):
    def __init__(self, parent=None, title="", icon_name=None, subtitle="", width=560, color_key="accent"):
        super().__init__(parent)
        self.setWindowTitle(f"{title} – FastDM" if title else "FastDM")
        self.setWindowIcon(icons.logo_icon())
        self.setMinimumWidth(width)
        self.root = QVBoxLayout(self)
        self.root.setContentsMargins(22, 20, 22, 18)
        self.root.setSpacing(14)
        if title:
            head = QHBoxLayout()
            head.setSpacing(12)
            if icon_name:
                head.addWidget(IconBadge(icon_name, color_key))
            tl = QVBoxLayout()
            tl.setSpacing(1)
            self.title_label = label(title, "H2")
            tl.addWidget(self.title_label)
            self.subtitle_label = label(subtitle, "Muted", wrap=True)
            self.subtitle_label.setVisible(bool(subtitle))
            tl.addWidget(self.subtitle_label)
            head.addLayout(tl, 1)
            self.head = head
            self.root.addLayout(head)
        self.body = QVBoxLayout()
        self.body.setSpacing(12)
        self.root.addLayout(self.body, 1)
        self.buttons = QHBoxLayout()
        self.buttons.setSpacing(8)
        self.root.addLayout(self.buttons)

    def showEvent(self, e):
        set_dark_titlebar(self)
        super().showEvent(e)
