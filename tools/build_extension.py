"""Build the browser extension for Chromium browsers and Firefox.

Output: extension/dist/chromium, extension/dist/firefox and zip files in dist/.
Usage:  python tools/build_extension.py [version] [out_dir]
"""
import json
import os
import re
import shutil
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "extension", "src")


def app_version():
    text = open(os.path.join(ROOT, "app", "fastdm", "__init__.py"), encoding="utf-8").read()
    return re.search(r'__version__\s*=\s*"([^"]+)"', text).group(1)


def manifest(target, version):
    m = {
        "manifest_version": 3,
        "name": "FastDM Browser Integration",
        "short_name": "FastDM",
        "version": version,
        "description": "Sends downloads and videos to the FastDM download manager for faster, resumable downloading.",
        "permissions": ["downloads", "contextMenus", "cookies", "storage", "webRequest", "tabs", "notifications", "nativeMessaging"],
        "host_permissions": ["<all_urls>"],
        "action": {
            "default_title": "FastDM",
            "default_popup": "popup.html",
            "default_icon": {"16": "icons/icon-16.png", "32": "icons/icon-32.png", "48": "icons/icon-48.png"},
        },
        "icons": {"16": "icons/icon-16.png", "32": "icons/icon-32.png", "48": "icons/icon-48.png", "128": "icons/icon-128.png"},
        "content_scripts": [
            {"matches": ["<all_urls>"], "js": ["content.js"], "all_frames": True, "run_at": "document_idle"}
        ],
    }
    if target == "firefox":
        m["background"] = {"scripts": ["background.js"]}
        m["browser_specific_settings"] = {
            "gecko": {
                "id": "fastdm@sakibsazzad600.github.io",
                "strict_min_version": "115.0",
                "data_collection_permissions": {"required": ["none"]},
            }
        }
    else:
        m["background"] = {"service_worker": "background.js"}
        # fixed key -> fixed extension id (cbhdegabmoaagafnmgacbmjmfjlbhemg), needed so the
        # FastDM app can allow this extension to start it through native messaging
        m["key"] = open(os.path.join(ROOT, "extension", "chromium-key.txt"), encoding="ascii").read().strip()
        m["minimum_chrome_version"] = "110"
    return m


def build(version=None, out=None):
    version = version or app_version()
    out = out or os.path.join(ROOT, "extension", "dist")
    for target in ("chromium", "firefox"):
        dst = os.path.join(out, target)
        shutil.rmtree(dst, ignore_errors=True)
        shutil.copytree(SRC, dst)
        with open(os.path.join(dst, "manifest.json"), "w", encoding="utf-8") as f:
            json.dump(manifest(target, version), f, indent=2)
        zpath = os.path.join(out, f"FastDM-extension-{target}-{version}.zip")
        with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
            for dirpath, _, files in os.walk(dst):
                for fn in files:
                    full = os.path.join(dirpath, fn)
                    z.write(full, os.path.relpath(full, dst))
        print("built", target, "->", zpath)


if __name__ == "__main__":
    build(sys.argv[1] if len(sys.argv) > 1 else None, sys.argv[2] if len(sys.argv) > 2 else None)
