"""End-to-end: real Chrome + FastDM extension + FastDM app (headless)."""
import json
import os
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(__file__))
import range_server as rs  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXT = os.path.join(ROOT, "extension", "dist", "chromium")
SHOTS = sys.argv[1] if len(sys.argv) > 1 else "/tmp/shots"

zip_data = rs.add_file("/files/test-archive.zip", 5 * 1024 * 1024 + 7)
vid_data = rs.add_file("/files/clip.mp4", 3 * 1024 * 1024)
srv = rs.serve()
base = f"http://127.0.0.1:{srv.server_address[1]}"
rs.DATA["/page.html"] = f"""<!doctype html><html><body style="font-family:sans-serif;background:#eee">
<h2>Test page</h2>
<p><a id="zip" href="{base}/files/test-archive.zip">Download archive</a></p>
<p><a href="{base}/files/a.pdf">doc</a> <a href="{base}/files/b.mp3">song</a></p>
<video id="v" src="{base}/files/clip.mp4" width="640" height="360" controls style="background:#000"></video>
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


ok = True
with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(
        tempfile.mkdtemp(), headless=False, executable_path="/usr/bin/google-chrome",
        args=[f"--disable-extensions-except={EXT}", f"--load-extension={EXT}", "--no-first-run"],
        viewport={"width": 1100, "height": 700},
    )
    time.sleep(2)
    sw = ctx.service_workers[0] if ctx.service_workers else ctx.wait_for_event("serviceworker", timeout=10000)
    ext_id = sw.url.split("/")[2]
    print("extension id", ext_id)
    page = ctx.new_page()
    page.goto(base + "/page.html")
    time.sleep(1)
    # 1) captured download
    page.click("#zip")
    for _ in range(40):
        items = state().get("items", [])
        if any(i["name"] == "test-archive.zip" and i["status"] == "completed" for i in items):
            break
        time.sleep(0.5)
    st = state()
    print("after zip:", st.get("items"))
    got = os.path.join(dl_dir, "Compressed", "test-archive.zip")
    if not (os.path.exists(got) and open(got, "rb").read() == zip_data):
        print("FAIL: zip not captured/downloaded correctly")
        ok = False
    else:
        print("PASS: browser download captured and completed")
    # 2) video button
    box = page.locator("#v").bounding_box()
    page.mouse.move(box["x"] + 200, box["y"] + 150)
    time.sleep(0.6)
    page.mouse.move(box["x"] + 210, box["y"] + 160)
    time.sleep(0.6)
    disp = page.evaluate("() => { const h = document.querySelector('fastdm-video-button'); return h ? [h.style.display, h.getBoundingClientRect().toJSON()] : null }")
    print("video button:", disp)
    page.screenshot(path=os.path.join(SHOTS, "browser-video-button.png"))
    if not disp or disp[0] != "block":
        print("FAIL: video button not shown")
        ok = False
    else:
        r = disp[1]
        page.mouse.click(r["x"] + 40, r["y"] + r["height"] / 2)
        for _ in range(30):
            if any(i["name"] == "clip.mp4" and i["status"] == "completed" for i in state().get("items", [])):
                break
            time.sleep(0.5)
        got = os.path.join(dl_dir, "Video", "clip.mp4")
        if os.path.exists(got) and open(got, "rb").read() == vid_data:
            print("PASS: video button sent the video and it downloaded")
        else:
            print("FAIL: video via button", state())
            ok = False
    # 3) popup + all links
    tab_id = None
    pop = ctx.new_page()
    pop.goto(f"chrome-extension://{ext_id}/popup.html")
    time.sleep(1)
    tab_id = pop.evaluate(f"async () => (await chrome.tabs.query({{url: '{base}/page.html'}}))[0].id")
    res = pop.evaluate(f"async () => await chrome.runtime.sendMessage({{type: 'allLinks', tabId: {tab_id}}})")
    print("allLinks:", res)
    media = pop.evaluate(f"async () => (await chrome.runtime.sendMessage({{type: 'status', tabId: {tab_id}}})).media")
    print("sniffed media:", [m["url"] for m in media])
    time.sleep(1)
    if not (res and res.get("ok") and state().get("batches")):
        print("FAIL: all links")
        ok = False
    else:
        print("PASS: all links ->", state()["batches"])
    pop.set_viewport_size({"width": 390, "height": 560})
    pop.evaluate("() => document.body.style.margin='0'")
    pop.screenshot(path=os.path.join(SHOTS, "popup.png"))
    ctx.close()
app.terminate()
print("ALL OK" if ok else "SOME FAILED")
