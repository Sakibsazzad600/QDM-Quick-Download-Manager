<p align="center"><img src="app/assets/logo-256.png" width="96" alt="QDM logo"></p>

<h1 align="center">QDM – Quick Download Manager</h1>
<p align="center">IDM-এর মতো দ্রুত download manager: multi-connection download, browser extension, YouTube/video download, queue আর scheduler।</p>

---

## Install (Windows)

1. [Releases](https://github.com/Sakibsazzad600/QDM-Quick-Download-Manager/releases) পেজ থেকে সর্বশেষ **QDM-Setup-x.y.z.exe** নামাও।
2. চালাও। "Windows protected your PC" দেখালে **More info → Run anyway** দাও (installer-এ paid code-signing certificate নেই, তাই এই সতর্কবার্তা আসে)।
3. Install শেষে QDM চালু হবে। এরপর Windows চালু হলে এটা নিজে থেকে tray-তে চালু থাকবে।

পরে নতুন version এলে QDM নিজেই জানাবে, **Update now** চাপলেই হবে।

## Browser extension

QDM install করলে extension-এর folder-ও সাথে আসে: Start menu → **QDM → Browser extension folder**।

**Chrome / Edge / Brave / Opera**

1. `chrome://extensions` খোলো (Edge-এ `edge://extensions`)।
2. উপরে ডান দিকে **Developer mode** চালু করো।
3. **Load unpacked** চেপে `extension\chromium` folder বেছে নাও।

**Firefox**: release-এ signed `.xpi` থাকলে সেটা Firefox-এ টেনে ছেড়ে দাও। না থাকলে test করার জন্য `about:debugging` → *This Firefox* → *Load Temporary Add-on* → `extension\firefox\manifest.json` (Firefox বন্ধ করলে এটা চলে যায়)।

> কোনো link-এ **Alt** চেপে ক্লিক করলে QDM সেটা ধরবে না, browser নিজেই নামাবে।

## Features

| | |
|---|---|
| ⚡ Download acceleration | একটা ফাইল ৮টা (সর্বোচ্চ ৩২টা) connection-এ ভাগ করে নামায়। কোনো অংশ আগে শেষ হলে বাকি অংশের কাজ ভাগ করে নেয় (dynamic segmentation)। |
| ⏯ Pause / resume | Net চলে গেলে, PC বন্ধ হলে বা app বন্ধ করলেও যেখানে থেমেছিল সেখান থেকে আবার শুরু হয়। ভুল হলে নিজে নিজে আবার চেষ্টা করে। |
| 🔗 Refresh download address | Link-এর মেয়াদ শেষ হলে নতুন link দিয়ে আগের জায়গা থেকেই চালিয়ে যায়। |
| 🌐 Browser integration | Chrome, Edge, Brave, Opera, Firefox: download নিজে থেকে ধরা, right-click menu, পেজের সব link একসাথে নামানো। |
| 🎬 Video download | ভিডিওর উপর "Download this video" বোতাম। YouTube, Facebook, Instagram, TikTok, X, Vimeo সহ ১০০০+ সাইট, quality বেছে নেওয়া (4K পর্যন্ত), MP3, playlist, subtitle। HLS/m3u8 stream-ও। |
| 📁 Categories | Video, Music, Compressed, Documents, Programs, Images: প্রতিটা আলাদা folder-এ যায়। |
| 🗓 Queues & scheduler | একাধিক queue, নির্দিষ্ট সময়ে শুরু বা বন্ধ, প্রতিদিন বা একবার। শেষ হলে shutdown, sleep বা hibernate। |
| 🐢 Speed limiter | মোট speed বা আলাদা আলাদা download-এর speed সীমিত রাখা যায়। |
| 🕷 Site Grabber | একটা website scan করে নির্দিষ্ট ধরনের সব ফাইল (যেমন সব PDF বা সব video) খুঁজে বের করে। |
| 🗜 ZIP preview | ZIP নামানোর আগেই ভেতরে কী আছে দেখা যায়, আর শুধু দরকারি ফাইলগুলো নামানো যায়। |
| 📋 Clipboard monitor | Download link copy করলেই ধরে ফেলে। |
| 📦 Batch download | অনেক link একসাথে, বা `file*.zip` ধরনের pattern (1 থেকে 100)। |
| 🔐 Site logins & proxy | Login লাগে এমন সাইটের username/password (Windows দিয়ে encrypt করা), HTTP/SOCKS5 proxy। |
| 🛡 Virus scan | Download শেষে Windows Defender (বা তোমার পছন্দের antivirus) দিয়ে scan। |
| 🎨 Modern UI | Dark/light theme, system tray, notification, শব্দ, drag & drop, keyboard shortcut। |

### Keyboard shortcuts

| Key | কাজ |
|---|---|
| `Ctrl+N` | নতুন URL |
| `Ctrl+V` (list-এ) | Copy করা link যোগ করা |
| `Ctrl+B` | Batch download |
| `Ctrl+R` / `Ctrl+P` | Resume / Pause |
| `Delete` / `Shift+Delete` | List থেকে মোছা / ফাইলসহ মোছা |
| `Ctrl+F` | Search |
| `Ctrl+,` | Settings |

## For developers

```bash
pip install -r requirements.txt
python app/main.py                         # run from source
python tools/build_extension.py            # build the extension into extension/dist
cd tests && python -m unittest test_engine # engine tests
```

Release: publish a GitHub release with a new tag like `v1.0.1`. GitHub Actions then builds the installer and attaches it to the release. Details are in [NOTES.md](NOTES.md).
