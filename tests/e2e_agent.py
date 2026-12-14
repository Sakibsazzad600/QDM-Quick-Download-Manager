"""E2E for agent mode: QDM is closed, a download arrives at the agent, QDM starts, downloads,
tells the agent "Download complete", then quits by itself when idle."""
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request

sys.path.insert(0, os.path.dirname(__file__))
import range_server as rs  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
data = tempfile.mkdtemp()
dl = tempfile.mkdtemp()
json.dump({"show_info_dialog": False, "show_progress_dialog": False, "done_notice": "corner",
           "download_dir": dl, "category_subfolders": False, "check_app_updates": False},
          open(os.path.join(data, "settings.json"), "w"))
env = dict(os.environ, FASTDM_DATA_DIR=data, QT_QPA_PLATFORM="offscreen", QDM_IDLE_EXIT="5")
file_data = rs.add_file("/f/big.bin", 3 * 1024 * 1024 + 11)
srv = rs.serve()
url = f"http://127.0.0.1:{srv.server_address[1]}/f/big.bin"

agent = subprocess.Popen([sys.executable, os.path.join(ROOT, "tests", "fake_agent.py"), data,
                          sys.executable, os.path.join(ROOT, "app", "main.py")],
                         env=env, stdout=subprocess.PIPE, text=True)
assert agent.stdout.readline().strip() == "AGENT READY"
ok = True


def check(cond, msg):
    global ok
    print(("PASS: " if cond else "FAIL: ") + msg)
    ok = ok and cond


def http(path, body=None, origin="chrome-extension://abc", token=None):
    h = {"Content-Type": "application/json"}
    if origin:
        h["Origin"] = origin
    if token:
        h["X-QDM-Token"] = token
    req = urllib.request.Request("http://127.0.0.1:9614" + path, data=body, headers=h,
                                 method="POST" if body is not None else "GET")
    op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with op.open(req, timeout=40) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, {}


def qdm_alive():
    import socket
    try:
        socket.create_connection(("127.0.0.1", 9615), 0.3).close()
        return True
    except OSError:
        return False


code, info = http("/ping")
check(code == 200 and info.get("agent"), f"agent answers /ping while QDM is closed ({info})")
check(not qdm_alive(), "QDM is not running at the start")
code, _ = http("/ping", origin="https://evil.example")
check(code == 403, "web pages are refused")

t0 = time.time()
code, res = http("/download", json.dumps({"url": url, "kind": "file", "filename": "big.bin"}).encode())
check(code == 200 and res.get("ok"), f"download accepted after starting QDM in {time.time() - t0:.1f}s")
check(qdm_alive(), "QDM runs on the internal port 9615")

code, info = http("/ping")
check(code == 200 and info.get("version") and not info.get("agent"), "with QDM running, /ping comes from QDM")

# /control needs the agent's token
tok = open(os.path.join(data, "agent.txt")).read().split("token=")[1].strip()
import urllib.error  # noqa: E402
req = urllib.request.Request("http://127.0.0.1:9615/control", data=b'{"cmd":"noop"}',
                             headers={"Content-Type": "application/json"}, method="POST")
try:
    urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=5)
    check(False, "/control without token refused")
except urllib.error.HTTPError as e:
    check(e.code == 403, "/control without token refused")

notified = None
deadline = time.time() + 60
os.set_blocking(agent.stdout.fileno(), False)
buf = ""
while time.time() < deadline and notified is None:
    try:
        buf += agent.stdout.read() or ""
    except TypeError:
        pass
    for line in buf.splitlines():
        if line.startswith("NOTIFY"):
            notified = line
    time.sleep(0.3)
out = os.path.join(dl, "big.bin")
check(os.path.exists(out) and open(out, "rb").read() == file_data, "file downloaded correctly")
check(bool(notified) and "Download complete" in notified, f"agent showed the notification ({notified})")

state = open(os.path.join(data, "agent-state.txt")).read()
check("port=9614" in state and "exts=" in state and "menu_open=" in state, "QDM wrote the agent state file")

t1 = time.time()
while time.time() - t1 < 40 and qdm_alive():
    time.sleep(0.5)
check(not qdm_alive(), f"QDM closed itself when idle ({time.time() - t1:.1f}s after finishing)")
code, info = http("/ping")
check(code == 200 and info.get("agent"), "agent still answers after QDM closed")

agent.kill()
print("ALL OK" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)
