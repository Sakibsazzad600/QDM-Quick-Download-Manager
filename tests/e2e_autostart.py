"""E2E: with FastDM closed, clicking the video button must start FastDM (native messaging).

Linux stand-in for the Windows registry entry: the host manifest goes to Chrome's
per-user NativeMessagingHosts folder and points at app/main.py.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request

sys.path.insert(0, os.path.dirname(__file__))
import range_server as rs  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXT = os.path.join(ROOT, "extension", "dist", "chromium")
SHOTS = sys.argv[1] if len(sys.argv) > 1 else "/tmp/shots"
os.makedirs(SHOTS, exist_ok=True)
sys.path.insert(0, os.path.join(ROOT, "app"))
from fastdm import CHROME_EXTENSION_ID, NATIVE_HOST_NAME  # noqa: E402

data_dir = tempfile.mkdtemp()
wrapper = os.path.join(tempfile.mkdtemp(), "fastdm-host.sh")
with open(wrapper, "w") as f:
    f.write(f'#!/bin/sh\nexport FASTDM_DATA_DIR="{data_dir}"\nexport QT_QPA_PLATFORM=offscreen\necho "$@" >> /tmp/fastdm-host.log\nexec "{sys.executable}" "{ROOT}/app/main.py" "$@"\n')
os.chmod(wrapper, 0o755)

profile = tempfile.mkdtemp()
host_dir = os.path.join(profile, "NativeMessagingHosts")
os.makedirs(host_dir)
json.dump({"name": NATIVE_HOST_NAME, "description": "test", "path": wrapper, "type": "stdio",
           "allowed_origins": [f"chrome-extension://{CHROME_EXTENSION_ID}/"]},
          open(os.path.join(host_dir, NATIVE_HOST_NAME + ".json"), "w"))

vid = rs.add_file("/files/clip.mp4", 3 * 1024 * 1024)
srv = rs.serve()
base = f"http://127.0.0.1:{srv.server_address[1]}"
rs.DATA["/page.html"] = f"""<!doctype html><html><body style="background:#eee;margin:0;padding:20px">
<video id="v" src="{base}/files/clip.mp4" width="640" height="360" style="background:#000"></video>
</body></html>""".encode()


def app_up():
    try:
        return urllib.request.urlopen("http://127.0.0.1:9614/ping", timeout=1).status == 200
    except Exception:
        return False


assert not app_up(), "FastDM is already running on 9614"
ok = True
with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(
        profile, headless=False, executable_path="/usr/bin/google-chrome",
        args=[f"--disable-extensions-except={EXT}", f"--load-extension={EXT}", "--no-first-run"],
        viewport={"width": 900, "height": 500},
    )
    time.sleep(2)
    sw = ctx.service_workers[0] if ctx.service_workers else ctx.wait_for_event("serviceworker", timeout=10000)
    ext_id = sw.url.split("/")[2]
    print("extension id", ext_id, "expected", CHROME_EXTENSION_ID)
    if ext_id != CHROME_EXTENSION_ID:
        print("FAIL: extension id is not fixed")
        ok = False
    sw.on("console", lambda m: print("SW:", m.text))
    page = ctx.new_page()
    page.goto(base + "/page.html")
    time.sleep(1)
    page.mouse.move(300, 200)
    time.sleep(0.8)
    page.screenshot(path=os.path.join(SHOTS, "logo-button.png"), clip={"x": 0, "y": 0, "width": 700, "height": 120})
    # click the logo (top-right of the video)
    box = page.evaluate("""() => { const h = document.querySelector('fastdm-video-button');
        const r = h.getBoundingClientRect(); return {x: r.left, y: r.top, w: r.width, h: r.height}; }""")
    print("button box", box)
    page.mouse.click(box["x"] + 12, box["y"] + 12)
    t0 = time.time()
    while time.time() - t0 < 30 and not app_up():
        time.sleep(0.5)
    if app_up():
        print(f"PASS: FastDM started by the extension in {time.time() - t0:.1f}s")
    else:
        print("FAIL: FastDM did not start")
        ok = False
    time.sleep(3)
    ctx.close()

subprocess.run(["pkill", "-f", f"{ROOT}/app/main.py"], check=False)
shutil.rmtree(data_dir, ignore_errors=True)
print("ALL OK" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)
