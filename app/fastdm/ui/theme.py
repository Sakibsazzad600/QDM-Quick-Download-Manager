"""Colours and Qt style sheets for the dark and light themes."""
from __future__ import annotations

from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication

DARK = {
    "name": "dark",
    "dark": True,
    "bg": "#0d1117",
    "surface": "#131922",
    "surface2": "#1a212c",
    "surface3": "#222a37",
    "hover": "#1f2733",
    "selected": "#1d3557",
    "border": "#263040",
    "text": "#e7ebf2",
    "muted": "#8a94a8",
    "faint": "#5b6578",
    "accent": "#3b82f6",
    "accent2": "#06b6d4",
    "accent_hover": "#5b97f8",
    "accent_text": "#ffffff",
    "success": "#22c55e",
    "warning": "#f59e0b",
    "danger": "#ef4444",
    "track": "#232b38",
    "shadow": "rgba(0,0,0,0.45)",
}

LIGHT = {
    "name": "light",
    "dark": False,
    "bg": "#f4f6fa",
    "surface": "#ffffff",
    "surface2": "#f1f4f9",
    "surface3": "#e8edf5",
    "hover": "#eef3fb",
    "selected": "#dbe8fd",
    "border": "#e1e6ef",
    "text": "#18202d",
    "muted": "#636d80",
    "faint": "#9aa3b4",
    "accent": "#2563eb",
    "accent2": "#0891b2",
    "accent_hover": "#3b76f0",
    "accent_text": "#ffffff",
    "success": "#16a34a",
    "warning": "#d97706",
    "danger": "#dc2626",
    "track": "#e5eaf2",
    "shadow": "rgba(15,23,42,0.12)",
}

def _t(name, dark, bg, surface, surface2, surface3, hover, selected, border, text, muted, faint,
       accent, accent2, accent_hover, track, success=None, warning=None, danger=None):
    return {
        "name": name, "dark": dark, "bg": bg, "surface": surface, "surface2": surface2, "surface3": surface3,
        "hover": hover, "selected": selected, "border": border, "text": text, "muted": muted, "faint": faint,
        "accent": accent, "accent2": accent2, "accent_hover": accent_hover, "accent_text": "#ffffff",
        "success": success or ("#22c55e" if dark else "#16a34a"),
        "warning": warning or ("#f59e0b" if dark else "#d97706"),
        "danger": danger or ("#ef4444" if dark else "#dc2626"),
        "track": track, "shadow": "rgba(0,0,0,0.45)" if dark else "rgba(15,23,42,0.12)",
    }


MIDNIGHT = _t("midnight", True, "#0e0b1f", "#15112b", "#1c1736", "#251f44", "#1f1a3b", "#33276b", "#2a2350",
              "#ece8ff", "#9d95c4", "#655e8c", "#8b5cf6", "#c084fc", "#a078f8", "#241e42")
AMOLED = _t("amoled", True, "#000000", "#0a0a0a", "#121212", "#1b1b1b", "#161616", "#0b2a3a", "#222222",
            "#f2f2f2", "#9a9a9a", "#5e5e5e", "#06b6d4", "#3b82f6", "#22c7e0", "#1a1a1a")
NORD = _t("nord", True, "#2e3440", "#3b4252", "#434c5e", "#4c566a", "#46505f", "#4d6a8a", "#4c566a",
          "#eceff4", "#b4bccb", "#7f8a9e", "#5e81ac", "#88c0d0", "#6f92bd", "#434c5e",
          success="#a3be8c", warning="#ebcb8b", danger="#bf616a")
EMERALD = _t("emerald", True, "#07130f", "#0c1c16", "#11251d", "#183026", "#142a21", "#13493a", "#1d3a2e",
             "#e4f4ec", "#8fb3a2", "#5a7d6d", "#10b981", "#34d399", "#2fc996", "#16302a")
ROSE = _t("rose", False, "#faf6f3", "#ffffff", "#f6efea", "#efe5df", "#f7ece8", "#fadbe0", "#eadfd8",
          "#2b2024", "#7a6a70", "#ab9da2", "#e11d48", "#f97316", "#ea3e63", "#efe3dc")
SKY = _t("sky", False, "#eef6fb", "#ffffff", "#eaf3f9", "#dceaf3", "#e6f1f8", "#cfe6f7", "#d7e6f0",
         "#10222f", "#58707f", "#93a8b5", "#0284c7", "#06b6d4", "#1a93d1", "#dbe9f2")

THEMES = {
    "dark": ("Dark", DARK),
    "light": ("Light", LIGHT),
    "midnight": ("Midnight Purple", MIDNIGHT),
    "amoled": ("Pure Black (AMOLED)", AMOLED),
    "nord": ("Nord Frost", NORD),
    "emerald": ("Emerald Night", EMERALD),
    "rose": ("Rose Light", ROSE),
    "sky": ("Sky Light", SKY),
}


def is_dark() -> bool:
    return bool(current.get("dark", True))


CATEGORY_COLORS = {
    "Compressed": "#f59e0b",
    "Documents": "#3b82f6",
    "Music": "#ec4899",
    "Programs": "#8b5cf6",
    "Video": "#ef4444",
    "Images": "#10b981",
    "Other": "#64748b",
}

CATEGORY_ICONS = {
    "Compressed": "mdi6.zip-box-outline",
    "Documents": "mdi6.file-document-outline",
    "Music": "mdi6.music-note",
    "Programs": "mdi6.application-outline",
    "Video": "mdi6.movie-open-outline",
    "Images": "mdi6.image-outline",
    "Other": "mdi6.file-outline",
}

current = dict(DARK)


def c(key: str) -> str:
    return current[key]


def qc(key: str) -> QColor:
    return QColor(current[key])


def set_theme(name: str):
    current.clear()
    current.update(THEMES.get(name, THEMES["dark"])[1])


def base_font() -> QFont:
    f = QFont()
    f.setFamilies(["Segoe UI Variable Text", "Segoe UI", "Nirmala UI", "Inter", "Noto Sans", "Noto Sans Bengali", "Microsoft YaHei UI", "Noto Sans CJK SC", "DejaVu Sans"])
    f.setPointSizeF(9.5)
    f.setHintingPreference(QFont.PreferNoHinting)
    return f


def apply(app: QApplication):
    p = current
    app.setFont(base_font())
    pal = QPalette()
    pal.setColor(QPalette.Window, QColor(p["bg"]))
    pal.setColor(QPalette.WindowText, QColor(p["text"]))
    pal.setColor(QPalette.Base, QColor(p["surface"]))
    pal.setColor(QPalette.AlternateBase, QColor(p["surface2"]))
    pal.setColor(QPalette.Text, QColor(p["text"]))
    pal.setColor(QPalette.Button, QColor(p["surface2"]))
    pal.setColor(QPalette.ButtonText, QColor(p["text"]))
    pal.setColor(QPalette.Highlight, QColor(p["accent"]))
    pal.setColor(QPalette.HighlightedText, QColor("#ffffff"))
    pal.setColor(QPalette.ToolTipBase, QColor(p["surface3"]))
    pal.setColor(QPalette.ToolTipText, QColor(p["text"]))
    pal.setColor(QPalette.PlaceholderText, QColor(p["faint"]))
    pal.setColor(QPalette.Link, QColor(p["accent"]))
    app.setPalette(pal)
    from .icons import check_svg_path, dot_svg_path

    css = stylesheet().replace(":/fastdm/check.svg", f'"{check_svg_path()}"').replace(":/fastdm/dot.svg", f'"{dot_svg_path()}"')
    app.setStyleSheet(css)


def stylesheet() -> str:
    p = current
    return f"""
* {{ outline: 0; }}
QWidget {{ color: {p['text']}; }}
QMainWindow, QDialog {{ background: {p['bg']}; }}
QToolTip {{ background: {p['surface3']}; color: {p['text']}; border: 1px solid {p['border']}; padding: 6px 8px; border-radius: 6px; }}

/* ---------- header ---------- */
#Header {{ background: {p['surface']}; border-bottom: 1px solid {p['border']}; }}
#AppTitle {{ font-size: 15pt; font-weight: 700; }}
#AppTitle2 {{ color: {p['muted']}; font-size: 8.5pt; }}
#ToolButton {{
    background: transparent; border: 1px solid transparent; border-radius: 9px;
    padding: 6px 9px; color: {p['text']}; font-weight: 500;
}}
#ToolButton:hover {{ background: {p['hover']}; border-color: {p['border']}; }}
#ToolButton:pressed {{ background: {p['surface3']}; }}
#ToolButton:disabled {{ color: {p['faint']}; }}
#ToolButton::menu-indicator {{ image: none; width: 0; }}
#ToolSep {{ background: {p['border']}; }}

QPushButton {{
    background: {p['surface2']}; border: 1px solid {p['border']}; border-radius: 8px;
    padding: 7px 16px; color: {p['text']}; font-weight: 500; min-height: 18px;
}}
QPushButton:hover {{ background: {p['surface3']}; }}
QPushButton:pressed {{ background: {p['border']}; }}
QPushButton:disabled {{ color: {p['faint']}; }}
QPushButton#Primary, QToolButton#Primary {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {p['accent']}, stop:1 {p['accent2']});
    border: none; color: {p['accent_text']}; font-weight: 600; padding: 8px 18px; border-radius: 9px;
}}
QPushButton#Primary:hover, QToolButton#Primary:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {p['accent_hover']}, stop:1 {p['accent2']});
}}
QPushButton#Primary:disabled {{ background: {p['surface3']}; color: {p['faint']}; }}
QPushButton#Danger {{ background: {p['danger']}; border: none; color: white; font-weight: 600; }}
QPushButton#Flat, QToolButton#Flat {{ background: transparent; border: none; padding: 6px; border-radius: 7px; }}
QPushButton#Flat:hover, QToolButton#Flat:hover {{ background: {p['hover']}; }}
QPushButton#Link {{ background: transparent; border: none; color: {p['accent']}; padding: 2px; }}
QPushButton#Link:hover {{ text-decoration: underline; }}
QPushButton::menu-indicator {{ subcontrol-position: right center; right: 8px; }}

/* ---------- inputs ---------- */
QLineEdit, QSpinBox, QTimeEdit, QDateEdit, QComboBox, QPlainTextEdit, QTextEdit {{
    background: {p['surface2']}; border: 1px solid {p['border']}; border-radius: 8px;
    padding: 6px 9px; selection-background-color: {p['accent']}; color: {p['text']};
}}
QLineEdit:focus, QSpinBox:focus, QTimeEdit:focus, QComboBox:focus, QPlainTextEdit:focus, QDateEdit:focus {{
    border: 1px solid {p['accent']};
}}
QLineEdit:read-only {{ color: {p['muted']}; }}
QLineEdit:disabled, QSpinBox:disabled, QComboBox:disabled {{ color: {p['faint']}; background: {p['surface']}; }}
#Search {{ border-radius: 9px; padding: 7px 10px 7px 30px; min-width: 150px; max-width: 260px; background: {p['surface2']}; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox QAbstractItemView {{
    background: {p['surface2']}; border: 1px solid {p['border']}; border-radius: 8px; padding: 4px;
    selection-background-color: {p['selected']}; selection-color: {p['text']};
}}
QSpinBox::up-button, QSpinBox::down-button, QTimeEdit::up-button, QTimeEdit::down-button,
QDateEdit::up-button, QDateEdit::down-button {{ width: 16px; border: none; background: transparent; }}

QCheckBox, QRadioButton {{ spacing: 8px; }}
QCheckBox::indicator, QRadioButton::indicator {{
    width: 16px; height: 16px; border: 1.5px solid {p['faint']}; background: {p['surface2']};
}}
QCheckBox::indicator {{ border-radius: 5px; }}
QRadioButton::indicator {{ border-radius: 9px; }}
QCheckBox::indicator:hover, QRadioButton::indicator:hover {{ border-color: {p['accent']}; }}
QCheckBox::indicator:checked {{ background: {p['accent']}; border-color: {p['accent']}; image: url(:/fastdm/check.svg); }}
QRadioButton::indicator:checked {{ background: {p['accent']}; border-color: {p['accent']}; image: url(:/fastdm/dot.svg); }}
QCheckBox:disabled, QRadioButton:disabled {{ color: {p['faint']}; }}

/* ---------- lists / tables ---------- */
QTableView {{
    background: {p['surface']}; border: none; gridline-color: transparent;
    selection-background-color: {p['selected']}; selection-color: {p['text']};
}}
QTableView::item {{ border-bottom: 1px solid {p['border']}; padding-left: 4px; }}
QTableView::item:hover {{ background: {p['hover']}; }}
QTableView::item:selected {{ background: {p['selected']}; }}
QHeaderView {{ background: {p['surface']}; }}
QHeaderView::section {{
    background: {p['surface']}; color: {p['muted']}; border: none; border-bottom: 1px solid {p['border']};
    padding: 9px 8px; font-weight: 600; font-size: 8.5pt; text-transform: uppercase;
}}
QHeaderView::section:hover {{ color: {p['text']}; }}
QHeaderView::down-arrow, QHeaderView::up-arrow {{ width: 10px; height: 10px; subcontrol-position: center right; right: 6px; }}

QListWidget, QTreeWidget {{
    background: {p['surface2']}; border: 1px solid {p['border']}; border-radius: 10px; padding: 4px;
}}
QListWidget::item, QTreeWidget::item {{ padding: 6px 8px; border-radius: 7px; }}
QListWidget::item:hover, QTreeWidget::item:hover {{ background: {p['hover']}; }}
QListWidget::item:selected, QTreeWidget::item:selected {{ background: {p['selected']}; color: {p['text']}; }}
QTreeWidget QHeaderView::section {{ background: {p['surface2']}; padding: 6px; }}

#Sidebar {{ background: {p['surface']}; border: none; border-right: 1px solid {p['border']}; border-radius: 0; padding: 10px 8px; }}
#Sidebar::item {{ padding: 8px 10px; margin: 1px 2px; border-radius: 8px; color: {p['muted']}; }}
#Sidebar::item:hover {{ background: {p['hover']}; color: {p['text']}; }}
#Sidebar::item:selected {{ background: {p['selected']}; color: {p['text']}; font-weight: 600; }}

#NavList {{ background: transparent; border: none; }}
#NavList::item {{ padding: 9px 12px; margin: 1px 0; border-radius: 8px; color: {p['muted']}; }}
#NavList::item:selected {{ background: {p['selected']}; color: {p['text']}; font-weight: 600; }}
#NavList::item:hover:!selected {{ background: {p['hover']}; color: {p['text']}; }}

/* ---------- containers ---------- */
#Card {{ background: {p['surface']}; border: 1px solid {p['border']}; border-radius: 12px; }}
#Card2 {{ background: {p['surface2']}; border: 1px solid {p['border']}; border-radius: 10px; }}
#Content {{ background: {p['surface']}; }}
#StatusBar {{ background: {p['surface']}; border-top: 1px solid {p['border']}; }}
#StatusText {{ color: {p['muted']}; font-size: 8.5pt; }}
#Muted {{ color: {p['muted']}; }}
#Faint {{ color: {p['faint']}; font-size: 8.5pt; }}
#H1 {{ font-size: 15pt; font-weight: 700; }}
#H2 {{ font-size: 11.5pt; font-weight: 650; }}
#H3 {{ font-weight: 650; }}
#Big {{ font-size: 20pt; font-weight: 700; }}
#Stat {{ font-size: 10.5pt; font-weight: 600; }}
#StatLabel {{ color: {p['muted']}; font-size: 8pt; text-transform: uppercase; }}
#Pill {{ background: {p['surface3']}; border-radius: 9px; padding: 2px 9px; color: {p['muted']}; font-size: 8.5pt; }}
#Banner {{ background: {p['surface2']}; border: 1px solid {p['border']}; border-radius: 10px; padding: 10px; }}
#Error {{ color: {p['danger']}; }}
#Success {{ color: {p['success']}; }}

QTabWidget::pane {{ border: 1px solid {p['border']}; border-radius: 10px; top: -1px; background: {p['surface']}; }}
QTabBar::tab {{ background: transparent; color: {p['muted']}; padding: 8px 14px; border: none; border-bottom: 2px solid transparent; }}
QTabBar::tab:selected {{ color: {p['text']}; border-bottom: 2px solid {p['accent']}; font-weight: 600; }}
QTabBar::tab:hover {{ color: {p['text']}; }}

QProgressBar {{ background: {p['track']}; border: none; border-radius: 5px; height: 10px; text-align: center; color: transparent; }}
QProgressBar::chunk {{ border-radius: 5px; background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {p['accent']}, stop:1 {p['accent2']}); }}

QMenu {{ background: {p['surface2']}; border: 1px solid {p['border']}; border-radius: 10px; padding: 6px; }}
QMenu::item {{ padding: 7px 26px 7px 12px; border-radius: 6px; }}
QMenu::item:selected {{ background: {p['selected']}; }}
QMenu::item:disabled {{ color: {p['faint']}; }}
QMenu::separator {{ height: 1px; background: {p['border']}; margin: 5px 8px; }}
QMenu::icon {{ padding-left: 8px; }}

QScrollBar:vertical {{ background: transparent; width: 11px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {p['surface3']}; border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {p['faint']}; }}
QScrollBar:horizontal {{ background: transparent; height: 11px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {p['surface3']}; border-radius: 4px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QSplitter::handle {{ background: {p['border']}; }}
QGroupBox {{ border: 1px solid {p['border']}; border-radius: 10px; margin-top: 14px; padding: 12px 10px 10px 10px; font-weight: 600; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 12px; padding: 0 4px; color: {p['muted']}; }}
QSlider::groove:horizontal {{ height: 4px; background: {p['track']}; border-radius: 2px; }}
QSlider::handle:horizontal {{ width: 14px; height: 14px; margin: -6px 0; border-radius: 7px; background: {p['accent']}; }}
QSlider::sub-page:horizontal {{ background: {p['accent']}; border-radius: 2px; }}
"""
