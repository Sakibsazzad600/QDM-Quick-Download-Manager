"""Run blocking work off the GUI thread and get the result back on it."""
from __future__ import annotations

import threading

from PySide6.QtCore import QObject, Signal


class _Bridge(QObject):
    done = Signal(object, object, object)  # callback, result, error


_bridge = None


def _deliver(cb, res, err):
    try:
        cb(res, err)
    except RuntimeError as e:
        # the dialog that asked for this result was closed meanwhile
        if "deleted" not in str(e) and "already" not in str(e):
            raise


def _get_bridge():
    global _bridge
    if _bridge is None:
        _bridge = _Bridge()
        _bridge.done.connect(_deliver)
    return _bridge


def run_bg(fn, callback, *args, **kwargs):
    """fn(*args) runs on a thread; callback(result, error) runs on the GUI thread."""
    bridge = _get_bridge()

    def work():
        try:
            res = fn(*args, **kwargs)
            bridge.done.emit(callback, res, None)
        except Exception as e:  # noqa
            bridge.done.emit(callback, None, e)

    t = threading.Thread(target=work, daemon=True)
    t.start()
    return t


class Invoker(QObject):
    """Call a function on the GUI thread from any thread."""

    call = Signal(object, tuple)

    def __init__(self):
        super().__init__()
        self.call.connect(lambda fn, a: fn(*a))

    def __call__(self, fn, *a):
        self.call.emit(fn, a)
