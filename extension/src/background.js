/* QDM browser integration – background script (Chromium service worker / Firefox event page). */
"use strict";

const api = globalThis.browser ?? globalThis.chrome;
const IS_FIREFOX = typeof globalThis.browser !== "undefined" && navigator.userAgent.includes("Firefox");

const DEFAULTS = { enabled: true, port: 9614, videoButton: true, videoButtonSize: "logo" };
let settings = { ...DEFAULTS };
let appInfo = null;
let appInfoTime = 0;
let bypassUntil = 0;
const media = new Map(); // tabId -> [{url, type, size, ct, time, title}]
let ready = null;

const MEDIA_SITES = /^https?:\/\/([a-z0-9-]+\.)*(youtube\.com|youtu\.be|youtube-nocookie\.com|facebook\.com|fb\.watch|instagram\.com|tiktok\.com|twitter\.com|x\.com|vimeo\.com|dailymotion\.com|twitch\.tv|reddit\.com|soundcloud\.com|bilibili\.com|ok\.ru|vk\.com|pinterest\.com|linkedin\.com|streamable\.com|bandcamp\.com|threads\.net|rumble\.com|kick\.com|mixcloud\.com|ted\.com|9gag\.com)\//i;

function init() {
  if (!ready) {
    ready = (async () => {
      try {
        settings = { ...DEFAULTS, ...(await api.storage.local.get(DEFAULTS)) };
      } catch (e) { /* keep defaults */ }
      try {
        if (api.storage.session) {
          const saved = await api.storage.session.get("media");
          for (const [k, v] of Object.entries(saved.media || {})) media.set(Number(k), v);
        }
      } catch (e) { /* ignore */ }
    })();
  }
  return ready;
}
init();

api.storage.onChanged.addListener((changes, area) => {
  if (area !== "local") return;
  for (const [k, v] of Object.entries(changes)) settings[k] = v.newValue;
  appInfo = null;
  appInfoTime = 0;
});

// ------------------------------------------------------------------ app API
function base() {
  return `http://127.0.0.1:${settings.port || 9614}`;
}

async function fetchTimeout(url, opts = {}, ms = 2500) {
  const ctl = new AbortController();
  const t = setTimeout(() => ctl.abort(), ms);
  try {
    return await fetch(url, { ...opts, signal: ctl.signal, cache: "no-store" });
  } finally {
    clearTimeout(t);
  }
}

// When QDM updates itself it also replaces the extension files in its install folder.
// If we were loaded from there, reloading picks up the new version (once per app version).
async function maybeSelfUpdate(info) {
  try {
    const mine = api.runtime.getManifest().version;
    if (!info || !info.version || info.version === mine) return;
    const { reloadedFor } = await api.storage.local.get({ reloadedFor: "" });
    if (reloadedFor === info.version) return;
    await api.storage.local.set({ reloadedFor: info.version });
    api.runtime.reload();
  } catch (e) { /* ignore */ }
}

async function ping(force = false) {
  await init();
  if (!force && Date.now() - appInfoTime < 8000) return appInfo;
  try {
    const r = await fetchTimeout(`${base()}/ping`, {}, 1500);
    appInfo = r.ok ? await r.json() : null;
  } catch (e) {
    appInfo = null;
  }
  maybeSelfUpdate(appInfo);
  appInfoTime = Date.now();
  return appInfo;
}

async function post(path, payload) {
  try {
    const r = await fetchTimeout(`${base()}${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }, 5000);
    return r.ok;
  } catch (e) {
    return false;
  }
}

async function cookiesFor(url) {
  try {
    const list = await api.cookies.getAll({ url });
    return list.map((c) => ({
      name: c.name, value: c.value, domain: c.domain, path: c.path, secure: c.secure,
      hostOnly: c.hostOnly, expirationDate: c.expirationDate || 0,
    }));
  } catch (e) {
    return [];
  }
}

async function sendDownload(d) {
  const payload = {
    url: d.url,
    filename: d.filename || "",
    referer: d.referer || "",
    pageUrl: d.pageUrl || d.referer || "",
    userAgent: navigator.userAgent,
    size: d.size || -1,
    mime: d.mime || "",
    kind: d.kind || "link",
    title: d.title || "",
    cookies: await cookiesFor(d.url),
    alt: d.alt || [],
  };
  if (d.pageUrl && d.pageUrl !== d.url) {
    // page cookies too (useful for video sites / CDNs that check them)
    const pc = await cookiesFor(d.pageUrl);
    const seen = new Set(payload.cookies.map((c) => c.domain + "|" + c.name));
    for (const c of pc) if (!seen.has(c.domain + "|" + c.name)) payload.cookies.push(c);
  }
  return post("/download", payload);
}

// Start the QDM app through native messaging (registered by the app itself).
const NATIVE_HOST = "com.sakibsazzad600.fastdm";
let launching = null;

async function launchApp() {
  try {
    await api.runtime.sendNativeMessage(NATIVE_HOST, { cmd: "start" });
  } catch (e) {
    // "Native host has exited" is normal: the helper starts QDM and quits.
  }
}

// Make sure the app is running; start it if needed. Returns ping info or null.
async function ensureApp(timeoutMs = 20000) {
  let info = await ping(true);
  if (info) return info;
  if (!launching) {
    launching = (async () => {
      await launchApp();
      const end = Date.now() + timeoutMs;
      while (Date.now() < end) {
        await new Promise((r) => setTimeout(r, 600));
        const i = await ping(true);
        if (i) return i;
      }
      return null;
    })().finally(() => { setTimeout(() => { launching = null; }, 0); });
  }
  return launching;
}

function notifyNotRunning() {
  try {
    api.notifications.create({
      type: "basic",
      iconUrl: api.runtime.getURL("icons/icon-128.png"),
      title: "QDM is not running",
      message: "QDM could not be started. Open QDM once from the Start menu, then try again.",
    });
  } catch (e) { /* ignore */ }
}

// ----------------------------------------------------------------- helpers
function extOf(name) {
  const m = /\.([a-z0-9]{1,8})$/i.exec(name || "");
  return m ? m[1].toLowerCase() : "";
}

function fileFromUrl(url) {
  try {
    const p = new URL(url).pathname;
    return decodeURIComponent(p.substring(p.lastIndexOf("/") + 1));
  } catch (e) {
    return "";
  }
}

function baseName(path) {
  return (path || "").split(/[\\/]/).pop();
}

function hostOf(url) {
  try { return new URL(url).hostname.toLowerCase(); } catch (e) { return ""; }
}

function excluded(url, list) {
  const hosts = [hostOf(url)];
  return (list || []).some((site) => {
    const s = String(site).trim().toLowerCase();
    return s && hosts.some((h) => h === s || h.endsWith("." + s));
  });
}

// --------------------------------------------------------- capture downloads
// Chromium: take the download in onDeterminingFilename. Chrome asks this
// before it opens its own "Save As" box, so that box never shows for files
// QDM takes, the real file name (from the server) is known, and old
// downloads from the browser's history never come here.
// Firefox has no such event, so it keeps using onCreated.
const CAN_HOLD = !!(api.downloads.onDeterminingFilename && !IS_FIREFOX);

// Decide whether QDM takes this download. Returns the details to send, or null.
async function wantDownload(item, beforeStart) {
  await init();
  if (!settings.enabled || Date.now() < bypassUntil) return null;
  const url = item.finalUrl || item.url || "";
  if (!/^https?:/i.test(url)) return null; // blob:, data:, file: stay in the browser
  if (item.byExtensionId && item.byExtensionId === api.runtime.id) return null;
  const info = (await ping()) || (await beforeStart());
  if (!info || !info.capture) return null;
  if (excluded(url, info.excluded) || excluded(item.referrer || "", info.excluded)) return null;
  const name = baseName(item.filename) || fileFromUrl(url);
  const ext = extOf(name);
  const mime = (item.mime || "").toLowerCase();
  const exts = info.exts || [];
  const take = ext ? exts.includes(ext) : (mime && !mime.startsWith("text/") && !mime.includes("html") && !mime.includes("json"));
  if (!take) return null;
  return {
    url, filename: ext ? name : "", referer: item.referrer || "", pageUrl: item.referrer || "",
    size: item.totalBytes > 0 ? item.totalBytes : item.fileSize || -1, mime, kind: "file",
  };
}

async function handOver(item, d) {
  try {
    await api.downloads.cancel(item.id);
  } catch (e) {
    return false;
  }
  api.downloads.erase({ id: item.id }).catch?.(() => {});
  const ok = await sendDownload(d);
  if (!ok) {
    // QDM went away – let the browser do it after all.
    bypassUntil = Date.now() + 4000;
    api.downloads.download({ url: d.url });
  }
  return true;
}

if (CAN_HOLD) {
  api.downloads.onDeterminingFilename.addListener((item, suggest) => {
    let answered = false;
    const letBrowser = () => {
      if (answered) return;
      answered = true;
      try { suggest(); } catch (e) { /* already decided */ }
    };
    (async () => {
      try {
        // While we wait here Chrome holds the download: no Save As box yet.
        const d = await wantDownload(item, () => ensureApp(15000));
        if (d && (await handOver(item, d))) {
          answered = true; // cancelled; the browser does nothing more
          return;
        }
      } catch (e) { /* fall through */ }
      letBrowser();
    })();
    return true; // we answer later
  });
} else {
  api.downloads.onCreated.addListener(async (item) => {
    let paused = false;
    const d = await wantDownload(item, async () => {
      // app closed: hold the browser download, start QDM, then decide
      try { await api.downloads.pause(item.id); paused = true; } catch (e) { /* ignore */ }
      return ensureApp(15000);
    });
    if (d && (await handOver(item, d))) return;
    if (paused) api.downloads.resume(item.id).catch?.(() => {});
  });
}

// ------------------------------------------------------------ context menus
function makeMenus() {
  api.contextMenus.removeAll(() => {
    const c = api.contextMenus;
    c.create({ id: "fdm-link", title: "Download with QDM", contexts: ["link"] });
    c.create({ id: "fdm-media", title: "Download this video/audio with QDM", contexts: ["video", "audio"] });
    c.create({ id: "fdm-image", title: "Download image with QDM", contexts: ["image"] });
    c.create({ id: "fdm-selection", title: "Download selected links with QDM", contexts: ["selection"] });
    c.create({ id: "fdm-all", title: "Download all links with QDM", contexts: ["page"] });
    c.create({ id: "fdm-page-video", title: "Download video from this page with QDM", contexts: ["page"] });
  });
}
api.runtime.onInstalled.addListener(makeMenus);
api.runtime.onStartup?.addListener(makeMenus);

api.contextMenus.onClicked.addListener(async (info, tab) => {
  const page = tab?.url || info.pageUrl || "";
  if (!(await ensureApp())) {
    notifyNotRunning();
    return;
  }
  switch (info.menuItemId) {
    case "fdm-link":
      await sendDownload({ url: info.linkUrl, referer: page, pageUrl: page, kind: "link" });
      break;
    case "fdm-image":
      await sendDownload({ url: info.srcUrl, referer: page, pageUrl: page, kind: "file" });
      break;
    case "fdm-media":
      await downloadVideo(tab, info.srcUrl || "", info.frameUrl || page);
      break;
    case "fdm-page-video":
      await downloadVideo(tab, "", page);
      break;
    case "fdm-all":
    case "fdm-selection": {
      const selection = info.menuItemId === "fdm-selection";
      let links = [];
      try {
        const res = await api.tabs.sendMessage(tab.id, { type: "collectLinks", selection }, { frameId: info.frameId || 0 });
        links = (res && res.links) || [];
      } catch (e) { /* content script missing (e.g. store pages) */ }
      if (selection && !links.length && info.selectionText) {
        links = (info.selectionText.match(/https?:\/\/\S+/g) || []).map((u) => ({ url: u }));
      }
      if (links.length) {
        await post("/batch", {
          links, referer: page, pageUrl: page, title: tab?.title ? `Links on "${tab.title}"` : "Download links",
          userAgent: navigator.userAgent, cookies: await cookiesFor(page),
        });
      }
      break;
    }
  }
});

// ----------------------------------------------------------- video sniffer
function saveMedia() {
  if (!api.storage.session) return;
  const obj = {};
  for (const [k, v] of media.entries()) obj[k] = v;
  api.storage.session.set({ media: obj }).catch?.(() => {});
}

function setBadge(tabId) {
  const n = (media.get(tabId) || []).length;
  try {
    api.action.setBadgeBackgroundColor({ color: "#3B82F6", tabId });
    api.action.setBadgeText({ text: n ? String(n) : "", tabId });
  } catch (e) { /* tab gone */ }
}

function addMedia(tabId, entry) {
  const list = media.get(tabId) || [];
  if (list.some((m) => m.url === entry.url)) return;
  // drop HLS variants once we have the master playlist from the same folder
  list.push(entry);
  while (list.length > 40) list.shift();
  media.set(tabId, list);
  setBadge(tabId);
  saveMedia();
}

// Facebook/Instagram players fetch one file in many byte ranges: strip the range
// parameters so we keep a single entry that downloads the whole stream.
function normalizeMediaUrl(url) {
  try {
    const u = new URL(url);
    if (/(fbcdn\.net|cdninstagram\.com)$/i.test(u.hostname)) {
      u.searchParams.delete("bytestart");
      u.searchParams.delete("byteend");
      return u.toString();
    }
  } catch (e) { /* ignore */ }
  return url;
}

api.webRequest.onHeadersReceived.addListener(
  (d) => {
    if (d.tabId < 0) return;
    const h = {};
    for (const x of d.responseHeaders || []) h[x.name.toLowerCase()] = x.value || "";
    const ct = (h["content-type"] || "").toLowerCase().split(";")[0].trim();
    const url = normalizeMediaUrl(d.url);
    if (/googlevideo\.com\/videoplayback/i.test(url)) return; // YouTube chunks: use the page instead
    let type = null;
    if (ct.includes("mpegurl") || /\.m3u8(\?|#|$)/i.test(url)) type = "hls";
    else if (ct === "application/dash+xml" || /\.mpd(\?|#|$)/i.test(url)) type = "dash";
    else if (ct.startsWith("video/") || ct.startsWith("audio/")) type = ct.startsWith("audio/") ? "audio" : "video";
    else return;
    if (type === "video" || type === "audio") {
      if (/\.(ts|m4s|m4f|aac)(\?|#|$)/i.test(url) || ct === "video/mp2t") return; // stream fragments
      const total = parseInt((h["content-range"] || "").split("/")[1] || h["content-length"] || "0", 10) || 0;
      if (total && total < 300 * 1024 && !/(fbcdn\.net|cdninstagram\.com)/i.test(url)) return;
      addMedia(d.tabId, { url, type, size: total, ct, time: Date.now(), name: fileFromUrl(url) });
    } else {
      addMedia(d.tabId, { url, type, size: 0, ct, time: Date.now(), name: fileFromUrl(url) });
    }
  },
  { urls: ["<all_urls>"], types: ["media", "xmlhttprequest", "other", "object", "sub_frame"].filter((t) => !IS_FIREFOX || t !== "sub_frame") },
  ["responseHeaders"]
);

api.tabs.onUpdated.addListener((tabId, change) => {
  if (change.url) {
    media.delete(tabId);
    setBadge(tabId);
    saveMedia();
  }
});
api.tabs.onRemoved.addListener((tabId) => {
  media.delete(tabId);
  saveMedia();
});

function bestMedia(tabId) {
  const list = media.get(tabId) || [];
  const hls = list.filter((m) => m.type === "hls" || m.type === "dash");
  if (hls.length) {
    // the first playlist seen is normally the master playlist
    return hls.find((m) => /master|index|playlist/i.test(m.url)) || hls[0];
  }
  const files = list.filter((m) => m.type === "video").sort((a, b) => (b.size || 0) - (a.size || 0));
  return files[0] || list[0] || null;
}

async function downloadVideo(tab, src, pageUrl) {
  const tabUrl = tab?.url || pageUrl;
  const title = tab?.title || "";
  if (MEDIA_SITES.test(pageUrl) || MEDIA_SITES.test(tabUrl)) {
    const target = MEDIA_SITES.test(pageUrl) ? pageUrl : tabUrl;
    // what the browser is actually playing: a fallback for stories and players yt-dlp can't read
    const alt = (tab ? media.get(tab.id) || [] : [])
      .filter((m) => m.type === "video" || m.type === "audio")
      .slice(-10).reverse()
      .map((m) => ({ url: m.url, type: m.type, size: m.size || 0, ct: m.ct || "" }));
    return sendDownload({ url: target, referer: tabUrl, pageUrl: target, kind: "page", title, alt });
  }
  if (src && /^https?:/i.test(src) && !/\.m3u8|\.mpd/i.test(src)) {
    return sendDownload({ url: src, referer: tabUrl, pageUrl: tabUrl, kind: "file", title });
  }
  if (src && /\.m3u8|\.mpd/i.test(src)) {
    return sendDownload({ url: src, referer: tabUrl, pageUrl: tabUrl, kind: "stream", title });
  }
  const best = tab ? bestMedia(tab.id) : null;
  if (best) {
    return sendDownload({
      url: best.url, referer: tabUrl, pageUrl: tabUrl, title,
      kind: best.type === "hls" || best.type === "dash" ? "stream" : "file",
    });
  }
  // let yt-dlp's generic extractor try the page itself
  return sendDownload({ url: tabUrl, referer: tabUrl, pageUrl: tabUrl, kind: "page", title });
}

// ---------------------------------------------------------------- messages
api.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  (async () => {
    await init();
    switch (msg?.type) {
      case "bypass":
        bypassUntil = Date.now() + 5000;
        return { ok: true };
      case "video": {
        if (!(await ensureApp())) {
          notifyNotRunning();
          return { ok: false, reason: "not-running" };
        }
        const ok = await downloadVideo(sender.tab, msg.src || "", msg.pageUrl || sender.url || "");
        return { ok };
      }
      case "startApp": {
        return { app: await ensureApp() };
      }
      case "status": {
        const info = await ping(true);
        return { app: info, settings, media: media.get(msg.tabId) || [] };
      }
      case "downloadMedia": {
        await ensureApp();
        const tab = await api.tabs.get(msg.tabId).catch(() => null);
        const page = tab?.url || "";
        const ok = await sendDownload({
          url: msg.url, referer: page, pageUrl: page, title: tab?.title || "",
          kind: msg.mediaType === "hls" || msg.mediaType === "dash" ? "stream" : "file",
        });
        return { ok };
      }
      case "downloadPage": {
        await ensureApp();
        const tab = await api.tabs.get(msg.tabId).catch(() => null);
        const ok = tab ? await downloadVideo(tab, "", tab.url) : false;
        return { ok };
      }
      case "allLinks": {
        await ensureApp();
        const tab = await api.tabs.get(msg.tabId).catch(() => null);
        if (!tab) return { ok: false };
        let links = [];
        try {
          const res = await api.tabs.sendMessage(tab.id, { type: "collectLinks", selection: false }, { frameId: 0 });
          links = (res && res.links) || [];
        } catch (e) { /* ignore */ }
        if (!links.length) return { ok: false, reason: "no-links" };
        const ok = await post("/batch", {
          links, referer: tab.url, pageUrl: tab.url, title: `Links on "${tab.title}"`,
          userAgent: navigator.userAgent, cookies: await cookiesFor(tab.url),
        });
        return { ok, count: links.length };
      }
      case "settings":
        return settings;
      default:
        return null;
    }
  })().then(sendResponse, () => sendResponse(null));
  return true; // async response
});
