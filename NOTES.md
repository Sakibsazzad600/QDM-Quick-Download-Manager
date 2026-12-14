# FastDM – developer notes

Working notes so any future session can pick up where the last one stopped.

## Layout

```
app/main.py                 entry point (single instance, --minimized, --selftest)
app/fastdm/
  __init__.py               version, repo name, extension port (9614)
  config.py                 data paths (%APPDATA%\FastDM), Settings, categories, capture file types
  models.py                 DownloadItem / Segment (+ statuses)
  netutil.py                filename parsing, sizes, RateLimiter, session/headers/cookies
  engine.py                 HttpDownloader: multi-connection segments, dynamic split, retries, resume
  media.py                  MediaDownloader: yt-dlp + ffmpeg (auto-installed into %APPDATA%\FastDM\tools)
  manager.py                DownloadManager: items, queues, scheduler, speed calc, virus scan, persistence
  server.py                 127.0.0.1:9614 JSON API for the extension (/ping, /download, /batch)
  updater.py                GitHub Releases update check + silent installer run
  secure.py                 DPAPI encryption for saved passwords
  app.py                    Controller: windows, tray, clipboard, dialogs flow, notifications
  ui/                       PySide6 UI (theme.py = colours + QSS, table.py = list painting, dialogs…)
extension/src/              MV3 extension (background.js, content.js, popup.*); built per browser by
tools/build_extension.py    -> extension/dist/{chromium,firefox}
installer/fastdm.iss        Inno Setup script
fastdm.spec                 PyInstaller (one-folder build)
.github/workflows/release.yml   tests + Windows build; publishes a release on tags v*
tests/                      engine unit tests, e2e browser test (Chrome + extension), UI screenshots
```

## How the pieces talk

* Extension → app: `POST http://127.0.0.1:9614/download` with url, referer, cookies, user agent and
  `kind` (`file` = captured download, `link` = auto-detect, `page`/`stream` = yt-dlp).
  Only requests without an Origin, or from extension origins, are accepted.
* Video pages (YouTube etc., see `media.MEDIA_SITES`) and m3u8/mpd streams go to yt-dlp.
  Everything else uses the built-in segmented HTTP engine.
* `manager.tick()` runs every 500 ms on the GUI thread; worker threads only touch their item and
  report back through a queue.

## Releasing

1. Bump `__version__` in `app/fastdm/__init__.py` (the tag also overrides it during the build).
2. Update `RELEASE_NOTES.md`.
3. On GitHub: Releases → Draft a new release → new tag `v1.2.3` on the branch with the code → Publish.
   The `release: published` event makes Actions build `FastDM-Setup-1.2.3.exe`, a portable zip and the
   extension zips and attach them to that release (takes ~10 min). Installed apps then find it through
   the updater. (Claude sessions can push branches but not tags, so the owner publishes releases.)
4. Firefox signing is optional: add repo secrets `AMO_JWT_ISSUER` / `AMO_JWT_SECRET`
   (addons.mozilla.org → Developer Hub → API keys) to get a signed `.xpi` in each release.

## Testing

* `cd tests && python -m unittest test_engine` – downloads against a local range server (pause/resume,
  retries, no-range servers, Content-Disposition, speed limit).
* `xvfb-run python tests/e2e_browser.py` – real Chrome + extension + app: captured download,
  video button, "download all links".
* `python tests/screenshots.py /tmp/shots dark|light` – renders every window for a visual check.

## Status / roadmap

Phase 1 (done, v1.0.0): engine, UI, extension, video (yt-dlp), queues + scheduler, batch, clipboard,
categories, speed limiter, proxy, site logins, virus scan, tray, auto-update, Site Grabber
(grabber.py), ZIP preview with single-file extraction (zippreview.py).

Next ideas:
* Synchronization queue (re-check finished files for newer versions)
* Android APK (later, separate project, probably Flutter)

## Auto-start from the browser (v1.0.2)
- The Chromium extension has a fixed `key` (extension/chromium-key.txt, public key only) so its id is always
  `cbhdegabmoaagafnmgacbmjmfjlbhemg`. Firefox uses the gecko id.
- On every start FastDM (frozen build only) writes native-messaging host manifests to `%APPDATA%\FastDM\native-host`
  and registers `com.sakibsazzad600.fastdm` under HKCU for Chrome, Edge, Brave, Chromium, Vivaldi and Firefox.
- When the app is closed the extension calls `sendNativeMessage`; the browser runs `FastDM.exe <origin>`,
  which starts `FastDM.exe --minimized --from-browser` detached and exits. Test: `tests/e2e_autostart.py`.
- FastDM has to be opened once after install for the registration to exist.

## Rename to QDM (v1.1.0)
- User-visible name is QDM / Quick Download Manager. Python package, repo name and env var `FASTDM_DATA_DIR` stay as they were.
- `%APPDATA%\FastDM` is moved to `%APPDATA%\QDM` on first start. The installer keeps the same AppId (upgrades in place),
  deletes `FastDM.exe`, the old Start-menu folder, desktop shortcut and the `FastDM` autostart value.
- 1.1.0–1.1.2 also carried `FastDM-Setup-<v>.exe` for old clients; dropped in 1.1.3 (owner reinstalled fresh).

## Languages
- `app/fastdm/i18n.py`; built-in files in `app/fastdm/lang/*.json`, user files in `<data>/languages/*.json`.
  English is the source text; `{}` in a key is a placeholder. Windows/menus are translated when shown, and
  `setText`/`setToolTip`/… calls go through `tr()`. The browser extension is English only.

## QDM Agent (v1.2.0)
- `agent/qdm_agent.c` – Win32 C, built in CI with `zig cc` (pip package `ziglang`). ~100 KB, a few MB of RAM.
- Owns the extension port (9614), tray icon, clipboard watch and schedule wake-up. QDM runs on port 9615
  ("agent mode", `fastdm/agentlink.py`), has no tray icon of its own, sends notifications to the agent and quits
  `IDLE_EXIT_SECONDS` (60) after it has nothing to do.
- Files in the data folder: `agent.txt` (agent → QDM: pid, port, token), `agent-state.txt` + `ping.json` (QDM → agent).
- Agent routes: `/ping` (proxied to QDM when it runs, else ping.json), `/download`, `/batch` (start QDM, then proxy),
  `/agent/status|notify|exit|reload` (token, no Origin). QDM route `/control` (token): show, addurl, quit.
- Tests: `tests/e2e_agent.py` (Python stand-in `tests/fake_agent.py` on Linux), `tests/agent_smoke.ps1` (real agent in CI),
  `tests/e2e_ext_update.py` (extension reloads itself after an update).

## Pending for the next version (not released, by request)
- Update check falls back to github.com/<repo>/releases/latest when the API answers 403 "rate limit exceeded"
  (60 unauthenticated API calls per hour per IP; shared IPs in Bangladesh hit it). See `updater._check_web`.
