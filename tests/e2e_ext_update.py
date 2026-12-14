"""E2E: the extension, loaded from QDM's folder, updates itself when QDM (the installer) replaced its files."""
import json
import os
import shutil
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "extension", "dist", "chromium")
ext_dir = os.path.join(tempfile.mkdtemp(), "chromium")  # stands for C:\...\QDM\extension\chromium
shutil.copytree(SRC, ext_dir)
OLD = json.load(open(os.path.join(ext_dir, "manifest.json")))["version"]
NEW = "9.9.9"
app_version = {"v": OLD}


class Ping(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        body = json.dumps({"ok": True, "app": "QDM", "version": app_version["v"], "capture": True, "exts": []}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        o = self.headers.get("Origin") or ""
        if o.startswith("chrome-extension://"):
            self.send_header("Access-Control-Allow-Origin", o)
        self.end_headers()
        self.wfile.write(body)


srv = ThreadingHTTPServer(("127.0.0.1", 9614), Ping)
threading.Thread(target=srv.serve_forever, daemon=True).start()
ok = True
with sync_playwright() as p:
    profile = tempfile.mkdtemp()
    os.makedirs(os.path.join(profile, "Default"))
    # like a real user who turned on Developer mode and used "Load unpacked"
    json.dump({"extensions": {"ui": {"developer_mode": True}}}, open(os.path.join(profile, "Default", "Preferences"), "w"))
    ctx = p.chromium.launch_persistent_context(
        profile, headless=False, executable_path="/usr/bin/google-chrome",
        args=[f"--disable-extensions-except={ext_dir}", f"--load-extension={ext_dir}", "--no-first-run"])
    sw = ctx.service_workers[0] if ctx.service_workers else ctx.wait_for_event("serviceworker", timeout=10000)
    v1 = sw.evaluate("chrome.runtime.getManifest().version")
    print("loaded version", v1)

    # "QDM update": the installer writes the new extension files, the new app reports the new version
    m = json.load(open(os.path.join(ext_dir, "manifest.json")))
    m["version"] = NEW
    json.dump(m, open(os.path.join(ext_dir, "manifest.json"), "w"), indent=2)
    app_version["v"] = NEW

    # the extension pings the app (popup, downloads …); force one ping now
    try:
        sw.evaluate("ping(true)")
    except Exception:
        pass  # the worker is torn down by the reload
    ext_id = sw.url.split("/")[2]
    v2 = None
    page = ctx.new_page()
    for _ in range(20):
        time.sleep(1)
        try:
            page.goto(f"chrome-extension://{ext_id}/popup.html")
            v2 = page.evaluate("chrome.runtime.getManifest().version")
        except Exception as e:
            v2 = f"error: {e.__class__.__name__}"
        if v2 == NEW:
            break
    print("version after update", v2)
    ok = v1 == OLD and v2 == NEW
    ctx.close()
srv.shutdown()
print("PASS: extension updated itself" if ok else "FAIL: extension did not update")
sys.exit(0 if ok else 1)
