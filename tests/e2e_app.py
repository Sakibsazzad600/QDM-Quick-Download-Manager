"""Run FastDM headless for browser end-to-end tests."""
import json, os, sys, tempfile, time
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["FASTDM_DATA_DIR"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
app = QApplication(sys.argv)
from fastdm.config import Settings
s = Settings(); s["show_info_dialog"] = False; s["show_progress_dialog"] = False; s["show_complete_dialog"] = False
s["proxy_mode"] = "none"; s["download_dir"] = sys.argv[1]; s["check_app_updates"] = False; s.save()
from fastdm.app import Controller
import fastdm.app as A
ctl = Controller(app)
# media pages would open a dialog: record instead
seen = []
orig = ctl.new_download
def spy(url, **kw):
    seen.append({"url": url, **{k: (v if k != "cookies" else len(v or [])) for k, v in kw.items()}})
    if kw.get("kind") == "media":
        return
    return orig(url, **kw)
ctl.new_download = spy
batches = []
ctl._handle_ext_batch = lambda data: batches.append(len(data.get("links") or []))
def dump():
    out = {"requests": seen, "batches": batches, "items": [{"name": i.filename, "status": i.status, "size": i.size, "err": i.error} for i in ctl.manager.items]}
    with open(sys.argv[2], "w") as f: json.dump(out, f)
t = QTimer(); t.timeout.connect(dump); t.start(500)
QTimer.singleShot(int(sys.argv[3]) * 1000, lambda: (dump(), ctl.quit(force=True)))
app.exec()
