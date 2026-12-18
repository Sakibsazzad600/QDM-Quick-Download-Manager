"""End-to-end: Chrome with "Ask where to save each file" turned on.

Chrome is started directly (no Playwright, which takes over downloads).
The test page clicks its own link. QDM must take the file before Chrome's
Save As box appears and use the server's real file name. A file QDM does not
take must still download normally in Chrome.
Needs an X display (Xvfb) and python-xlib.
"""
import json
import os
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(__file__))
import range_server as rs  # noqa: E402
from Xlib import display as xdisplay  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXT = os.path.join(ROOT, "extension", "dist", "chromium")

data = rs.add_file("/files/x123cd", 2 * 1024 * 1024 + 3)  # server names it "বাংলা file.zip"
rs.DATA["/files/notes.qdmskip"] = b"QDM does not take this type\n"
srv = rs.serve()
base = f"http://127.0.0.1:{srv.server_address[1]}"
for name, target in (("take", "x123cd"), ("skip", "notes.qdmskip")):
    rs.DATA[f"/{name}.html"] = f"""<!doctype html><html><body>
<a id="a" href="{base}/files/{target}">file</a>
<script>setTimeout(() => document.getElementById("a").click(), 3000)</script>
</body></html>""".encode()

dl_dir = tempfile.mkdtemp()
state_file = os.path.join(tempfile.mkdtemp(), "state.json")
app = subprocess.Popen([sys.executable, os.path.join(os.path.dirname(__file__), "e2e_app.py"), dl_dir, state_file, "60"])
time.sleep(4)


def state():
    try:
        return json.load(open(state_file))
    except Exception:
        return {}


def window_titles():
    d = xdisplay.Display()
    out = []

    def walk(w):
        try:
            n = w.get_wm_name()
            if n:
                out.append(str(n))
            for c in w.query_tree().children:
                walk(c)
        except Exception:
            pass
    walk(d.screen().root)
    d.close()
    return out


def chrome(page, prompt, chrome_dl):
    prof = tempfile.mkdtemp()
    os.makedirs(os.path.join(prof, "Default"))
    json.dump({"download": {"prompt_for_download": prompt, "default_directory": chrome_dl,
                            "directory_upgrade": True},
               "savefile": {"default_directory": chrome_dl}},
              open(os.path.join(prof, "Default", "Preferences"), "w"))
    return subprocess.Popen(["/usr/bin/google-chrome", f"--user-data-dir={prof}",
                             f"--disable-extensions-except={EXT}", f"--load-extension={EXT}",
                             "--disable-features=DisableLoadExtensionCommandLineSwitch",
                             "--no-first-run", "--no-default-browser-check", f"{base}/{page}.html"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


ok = True

# A) "Ask where to save" ON: QDM takes it, no Save As box, real name
chrome_dl = tempfile.mkdtemp()
proc = chrome("take", True, chrome_dl)
want = "বাংলা file.zip"
for _ in range(50):
    if any(i["name"] == want and i["status"] == "completed" for i in state().get("items", [])):
        break
    time.sleep(0.5)
time.sleep(1.5)
titles = window_titles()
print("QDM items:", state().get("items"))
print("windows:", [t for t in titles if t.strip()])
got = os.path.join(dl_dir, "Compressed", want)
if os.path.exists(got) and open(got, "rb").read() == data:
    print("PASS: QDM took it with the real file name")
else:
    print("FAIL: QDM did not download it under the real name")
    ok = False
if any("save" in t.lower() for t in titles):
    print("FAIL: Chrome's Save As box is open")
    ok = False
else:
    print("PASS: no Save As box")
if os.listdir(chrome_dl):
    print("FAIL: Chrome saved something too:", os.listdir(chrome_dl))
    ok = False
proc.terminate()
time.sleep(1)

# C) "Ask where to save" OFF: QDM still takes the file (the usual setting)
chrome_dl = tempfile.mkdtemp()
rs.DATA["/files/plain.zip"] = data2 = os.urandom(1024 * 1024 + 5)
rs.DATA["/take2.html"] = rs.DATA["/take.html"].replace(b"x123cd", b"plain.zip")
proc = chrome("take2", False, chrome_dl)
for _ in range(50):
    if any(i["name"] == "plain.zip" and i["status"] == "completed" for i in state().get("items", [])):
        break
    time.sleep(0.5)
time.sleep(1)
got = os.path.join(dl_dir, "Compressed", "plain.zip")
if os.path.exists(got) and open(got, "rb").read() == data2 and not os.listdir(chrome_dl):
    print("PASS: QDM takes downloads with the normal Chrome setting too")
else:
    print("FAIL: normal capture", os.path.exists(got), os.listdir(chrome_dl))
    ok = False
proc.terminate()
time.sleep(1)

# B) "Ask where to save" OFF: a file QDM does not take still downloads in Chrome
chrome_dl = tempfile.mkdtemp()
proc = chrome("skip", False, chrome_dl)
for _ in range(30):
    if "notes.qdmskip" in os.listdir(chrome_dl):
        break
    time.sleep(0.5)
if "notes.qdmskip" in os.listdir(chrome_dl):
    print("PASS: Chrome still downloads files QDM does not take")
else:
    print("FAIL: Chrome did not download the untaken file:", os.listdir(chrome_dl))
    ok = False
proc.terminate()

app.terminate()
srv.shutdown()
print("ALL OK" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)
