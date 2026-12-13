"""Icons: app logo, themed glyph icons and file-type badges."""
from __future__ import annotations

from functools import lru_cache

import qtawesome as qta
from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPixmap
from PySide6.QtSvg import QSvgRenderer

from ..config import DATA_DIR
from . import theme

LOGO_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">
  <defs>
    <linearGradient id="g" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#3B82F6"/>
      <stop offset="1" stop-color="#06B6D4"/>
    </linearGradient>
    <linearGradient id="s" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#ffffff" stop-opacity="0.28"/>
      <stop offset="0.5" stop-color="#ffffff" stop-opacity="0"/>
    </linearGradient>
  </defs>
  <rect x="8" y="8" width="240" height="240" rx="58" fill="url(#g)"/>
  <rect x="8" y="8" width="240" height="240" rx="58" fill="url(#s)"/>
  <path d="M128 52 v92" stroke="#fff" stroke-width="26" stroke-linecap="round"/>
  <path d="M84 110 L128 154 L172 110" fill="none" stroke="#fff" stroke-width="26" stroke-linecap="round" stroke-linejoin="round"/>
  <path d="M66 168 v14 a20 20 0 0 0 20 20 h84 a20 20 0 0 0 20 -20 v-14" fill="none" stroke="#fff" stroke-width="22" stroke-linecap="round" stroke-linejoin="round" opacity="0.92"/>
</svg>"""

CHECK_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">
<path d="M3.5 8.5 L6.6 11.4 L12.5 4.8" fill="none" stroke="#ffffff" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/></svg>"""


DOT_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><circle cx="8" cy="8" r="3.4" fill="#ffffff"/></svg>"""


def dot_svg_path() -> str:
    p = DATA_DIR / "dot.svg"
    if not p.exists():
        p.write_text(DOT_SVG, "utf-8")
    return str(p).replace("\\", "/")


def check_svg_path() -> str:
    p = DATA_DIR / "check.svg"
    if not p.exists():
        p.write_text(CHECK_SVG, "utf-8")
    return str(p).replace("\\", "/")


def svg_pixmap(svg: str, size: int) -> QPixmap:
    r = QSvgRenderer(QByteArray(svg.encode()))
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    r.render(p, QRectF(0, 0, size, size))
    p.end()
    return pm


@lru_cache(maxsize=None)
def logo_icon() -> QIcon:
    ic = QIcon()
    for s in (16, 20, 24, 32, 48, 64, 128, 256):
        ic.addPixmap(svg_pixmap(LOGO_SVG, s))
    return ic


def logo_pixmap(size: int) -> QPixmap:
    return svg_pixmap(LOGO_SVG, size)


def icon(name: str, color: str | None = None, active: str | None = None) -> QIcon:
    col = color or theme.c("text")
    return qta.icon(name, color=col, color_active=active or col, color_disabled=theme.c("faint"))


def muted(name: str) -> QIcon:
    return icon(name, theme.c("muted"))


def colored(name: str, key: str) -> QIcon:
    return icon(name, theme.c(key))


_badges: dict = {}


def file_badge(category: str, size: int = 32, kind: str = "") -> QPixmap:
    """Rounded colourful square with the category glyph."""
    key = (category, size, kind, theme.current["name"])
    if key in _badges:
        return _badges[key]
    color = QColor(theme.CATEGORY_COLORS.get(category, theme.CATEGORY_COLORS["Other"]))
    glyph = theme.CATEGORY_ICONS.get(category, theme.CATEGORY_ICONS["Other"])
    if kind == "media" and category in ("Video", "Other"):
        glyph = "mdi6.play-circle-outline"
    pm = QPixmap(size * 2, size * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, size, size), size * 0.28, size * 0.28)
    bg = QColor(color)
    bg.setAlpha(46 if theme.current["name"] == "dark" else 34)
    p.fillPath(path, bg)
    g = qta.icon(glyph, color=color.name()).pixmap(QSize(int(size * 0.62) * 2, int(size * 0.62) * 2))
    g.setDevicePixelRatio(2)
    off = size * 0.19
    p.drawPixmap(int(off), int(off), g)
    p.end()
    _badges[key] = pm
    return pm


def clear_cache():
    _badges.clear()
