## QDM – Quick Download Manager

### What's new in 1.2.2
- Fixed: when you click a download, only QDM's window opens now. Chrome's own "Save As" box no longer appears next to it, even if "Ask where to save each file" is turned on in Chrome.
- QDM now gets the file's real name from the website (for example `CINEFREAK.TOP - Movie (2026) 1080p.mkv` instead of a name made from the link).
- Old downloads from the browser's history still never pop up in QDM.

### What's new in 1.2.1
- Fixed: **Check for updates** no longer fails with "403 rate limit exceeded". If GitHub's API is busy, QDM checks the release page instead and tells you when you already have the latest version.
- Clearer message when GitHub really can't be reached.
- Fixed: after adding the extension (or opening the browser), old downloads from the browser's history no longer pop up in QDM. Only downloads you start now are caught.

### What's new in 1.2.0
- **Much lighter in the background.** A tiny helper, *QDM Agent*, now keeps the tray icon, catches downloads from the browser and the clipboard, and wakes QDM for scheduled queues. QDM itself only runs while there is work and closes itself one minute after the window is closed and nothing is downloading.
- File and video windows open straight away: the size from the browser is shown at once, and the usual video qualities are listed immediately (real sizes fill in when ready).
- While downloading with the window closed, QDM gives unused memory back to Windows.

### What's new in 1.1.4
- Fixed: a new Facebook/Instagram video with the same title as an earlier one no longer shows the old file; each download gets its own name ("Facebook (2).mp4" …).
- The video button on Facebook, Instagram and TikTok feeds now sends that post's own link, not the page you are on.

### What's new in 1.1.3
- Release files are only named QDM now.

### What's new in 1.1.2
- The GitHub project moved to github.com/Sakibsazzad600/QDM-Quick-Download-Manager; updates now come from there.

### What's new in 1.1.1
- 10 languages built in (Settings → General → Language): English, বাংলা, हिन्दी, اردو, العربية, Español, Français, Português, Bahasa Indonesia, 中文. Arabic and Urdu use a right-to-left layout.

### What's new in 1.1.0
- New name: **QDM – Quick Download Manager** (was FastDM). Your downloads, settings and video tools are kept.
- The logo is the same, now purple.
- Language option (Settings → General → Language): English and বাংলা.

### What's new in 1.0.4
- When a download finishes, choose **one**: a box in the middle (like IDM), a small notification in the bottom-right corner, or nothing. Change it in Settings → Notifications, the tray menu, or the ⋯ menu.
- **Keep PC awake while downloading** (Settings → General, tray menu, ⋯ menu). The PC can sleep again as soon as downloads finish.
- 8 themes: Dark, Light, Midnight Purple, Pure Black (AMOLED), Nord Frost, Emerald Night, Rose Light, Sky Light (palette button at the top right).
- New versions are released automatically and QDM asks to update (also checks every few hours while running).
- The browser extension updates itself after QDM updates, if it was loaded from QDM's own *Browser extension folder*.
- Earlier fixes (1.0.1–1.0.3): YouTube downloads (Deno helper), QDM starts itself from the browser, logo-style video button, exact quality list, browser-player fallback for stories, bigger site-login form.

**Install:** download `QDM-Setup-*.exe` below and run it. If Windows shows "Windows protected your PC", click **More info → Run anyway**.

**Browser extension:** after installing, open Start menu → QDM → *Browser extension folder*. In Chrome/Edge/Brave go to `chrome://extensions`, turn on **Developer mode**, click **Load unpacked**, and choose the `chromium` folder.

### What's inside
- Multi-connection downloads (up to 32) with dynamic segmentation, pause/resume and automatic retries
- Browser integration for Chrome, Edge, Brave, Opera and Firefox: download capture, right-click menu, "Download all links"
- "Download this video" button: YouTube and 1000+ sites (powered by yt-dlp, which updates itself), quality choice, MP3, playlists, subtitles, HLS streams
- Categories with their own folders, multiple queues, a scheduler (start/stop time, shut down when done)
- Site Grabber (find all files of a type on a website) and ZIP preview (download only the files you need from a ZIP)
- Speed limiter, clipboard monitor, batch/pattern downloads, refresh expired links
- Proxy (HTTP/SOCKS5), site logins (encrypted), virus scan after download
- Dark and light themes, tray icon, notifications, automatic app updates

### Assets
- `QDM-Setup-*.exe`: installer (recommended)
- `QDM-Portable-*.zip`: no-install version
- `QDM-extension-chromium-*.zip` / `-firefox-*.zip`: browser extension
