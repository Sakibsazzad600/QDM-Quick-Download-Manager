"""Interface languages.

English is the built-in language: every text in the code is English and is used
when a translation is missing. A language is a JSON file:

    {"name": "বাংলা", "code": "bn", "strings": {"Add URL": "URL যোগ করুন", "{} active": "{} চলছে"}}

Built-in files live in fastdm/lang/. Anyone can add another language by putting a
file in <data folder>/languages/ (Settings → General → Add a language… writes a
template with every English text in it).

Texts are translated in three ways:
* ``tr(text)`` where code builds a text at run time,
* every window, dialog and menu is translated when it is shown (``install``),
* ``{}`` in a key matches any value, so "Scanned 3 pages" finds "Scanned {} pages".
"""
from __future__ import annotations

import json
import logging
import re
import sys
from pathlib import Path

from .config import DATA_DIR

log = logging.getLogger("fastdm.i18n")

BUILTIN_DIR = (Path(getattr(sys, "_MEIPASS", "")) / "fastdm" / "lang") if getattr(sys, "frozen", False) \
    else Path(__file__).resolve().parent / "lang"
USER_DIR = DATA_DIR / "languages"

_strings: dict[str, str] = {}
_templates: list[tuple[re.Pattern, str]] = []
_code = "en"


def available() -> list[tuple[str, str]]:
    """[(code, display name)] with English first."""
    langs = {"en": "English"}
    for folder in (BUILTIN_DIR, USER_DIR):
        try:
            files = sorted(folder.glob("*.json"))
        except OSError:
            continue
        for p in files:
            if p.stem == "template":
                continue
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
                langs[d.get("code") or p.stem] = d.get("name") or p.stem
            except Exception:
                log.warning("bad language file %s", p)
    items = list(langs.items())
    # English first, then Bangla, then the rest by name
    return sorted(items, key=lambda kv: (kv[0] != "en", kv[0] != "bn", kv[1].lower()))


RTL = {"ar", "ur", "fa", "he"}


def is_rtl() -> bool:
    return _code in RTL


def _load_file(code: str) -> dict:
    for folder in (USER_DIR, BUILTIN_DIR):  # a user's file can improve a built-in one
        for p in (folder / f"{code}.json",):
            if p.exists():
                try:
                    return json.loads(p.read_text(encoding="utf-8")).get("strings") or {}
                except Exception:
                    log.exception("could not read %s", p)
    for folder in (USER_DIR, BUILTIN_DIR):
        for p in folder.glob("*.json") if folder.exists() else []:
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
                if d.get("code") == code:
                    return d.get("strings") or {}
            except Exception:
                pass
    return {}


def set_language(code: str):
    global _code
    _code = code or "en"
    _strings.clear()
    _templates.clear()
    if _code == "en":
        return
    for k, v in _load_file(_code).items():
        if not isinstance(k, str) or not isinstance(v, str) or not v.strip():
            continue
        if "{}" in k:
            pat = "^" + re.escape(k).replace(r"\{\}", "(.+?)") + "$"
            # a count ("{} files", "{} of") must be a number, so a file name like "my files" is left alone
            pat = re.sub(r"\(\.\+\?\)(?=(\\ |\s)(files|pages|links|videos|selected|active|download|of|unpacked|downloading)\b)",
                         r"([\\d.,]+)", pat)
            _templates.append((re.compile(pat, re.S), v))
        else:
            _strings[k] = v
    # longer templates first, so the most specific one wins
    _templates.sort(key=lambda t: -len(t[0].pattern))


def current() -> str:
    return _code


def tr(text: str) -> str:
    if _code == "en" or not text or not isinstance(text, str):
        return text
    hit = _strings.get(text)
    if hit is not None:
        return hit
    core = text.strip()
    if core != text and core in _strings:
        lead = text[: len(text) - len(text.lstrip())]
        tail = text[len(text.rstrip()):]
        return lead + _strings[core] + tail
    for pat, out in _templates:
        m = pat.match(text)
        if m:
            parts = [tr(g) for g in m.groups()]
            res = out
            for p in parts:
                res = res.replace("{}", p, 1)
            return res
    return text


# ------------------------------------------------------------------ Qt side
def translate_tree(root):
    """Translate every visible text inside a window (labels, buttons, menus …)."""
    if _code == "en":
        return
    from PySide6.QtWidgets import (
        QAbstractButton,
        QComboBox,
        QGroupBox,
        QLabel,
        QLineEdit,
        QListWidget,
        QMenu,
        QPlainTextEdit,
        QTabWidget,
        QTreeWidget,
        QWidget,
    )

    widgets = [root] + root.findChildren(QWidget)
    for w in widgets:
        try:
            if w.isWindow() and w.windowTitle():
                w.setWindowTitle(tr(w.windowTitle()))
            if w.toolTip():
                w.setToolTip(tr(w.toolTip()))
            if isinstance(w, QLabel):
                if w.text():
                    w.setText(tr(w.text()))
            elif isinstance(w, QAbstractButton):
                if w.text():
                    w.setText(tr(w.text()))
            elif isinstance(w, QGroupBox):
                w.setTitle(tr(w.title()))
            elif isinstance(w, QLineEdit):
                if w.placeholderText():
                    w.setPlaceholderText(tr(w.placeholderText()))
            elif isinstance(w, QPlainTextEdit):
                if w.placeholderText():
                    w.setPlaceholderText(tr(w.placeholderText()))
            elif isinstance(w, QComboBox):
                for i in range(w.count()):
                    w.setItemText(i, tr(w.itemText(i)))
            elif isinstance(w, QListWidget):
                for i in range(w.count()):
                    it = w.item(i)
                    it.setText(tr(it.text()))
            elif isinstance(w, QTreeWidget):
                hi = w.headerItem()
                for c in range(w.columnCount()):
                    hi.setText(c, tr(hi.text(c)))
            elif isinstance(w, QTabWidget):
                for i in range(w.count()):
                    w.setTabText(i, tr(w.tabText(i)))
            if isinstance(w, QMenu):
                translate_menu(w)
            for a in w.actions():
                if a.text():
                    a.setText(tr(a.text()))
                if a.menu():
                    translate_menu(a.menu())
        except RuntimeError:  # widget deleted meanwhile
            continue


def translate_menu(menu):
    if _code == "en" or menu is None:
        return
    try:
        if menu.title():
            menu.setTitle(tr(menu.title()))
        for a in menu.actions():
            if a.text():
                a.setText(tr(a.text()))
            if a.menu() and a.menu() is not menu:
                translate_menu(a.menu())
    except RuntimeError:
        pass


_filter = None


def apply_direction(app):
    from PySide6.QtCore import Qt

    app.setLayoutDirection(Qt.RightToLeft if is_rtl() else Qt.LeftToRight)


def install(app):
    """Translate every window and menu automatically when it appears."""
    global _filter
    apply_direction(app)
    from PySide6.QtCore import QEvent, QObject
    from PySide6.QtWidgets import QMenu, QWidget

    class _Filter(QObject):
        def eventFilter(self, obj, ev):
            if _code != "en" and ev.type() == QEvent.Show and isinstance(obj, QWidget):
                if isinstance(obj, QMenu):
                    translate_menu(obj)
                elif obj.isWindow():
                    translate_tree(obj)
            return False

    if _filter is None:
        _filter = _Filter(app)
        app.installEventFilter(_filter)
        _patch_setters()


def _patch_setters():
    """Texts that code changes later (status lines, counters …) go through tr() too."""
    from PySide6.QtWidgets import QAbstractButton, QLabel, QLineEdit, QWidget

    def wrap(cls, name):
        orig = getattr(cls, name)

        def f(self, text, *a):
            return orig(self, tr(text) if isinstance(text, str) else text, *a)

        setattr(cls, name, f)

    wrap(QLabel, "setText")
    wrap(QAbstractButton, "setText")
    wrap(QLineEdit, "setPlaceholderText")
    wrap(QWidget, "setToolTip")
    wrap(QWidget, "setWindowTitle")


def write_template() -> Path:
    """A file with every English text, for someone who wants to add a language."""
    USER_DIR.mkdir(parents=True, exist_ok=True)
    keys = {}
    for k in _load_file("bn"):
        keys[k] = ""
    path = USER_DIR / "template.json"
    data = {
        "name": "My language (write its name here)",
        "code": "xx  (two letters, e.g. es, hi, ar – then rename this file to xx.json)",
        "strings": keys,
    }
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return path
