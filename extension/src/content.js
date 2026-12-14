/* QDM content script: video download button, Alt+click bypass, link collector. */
(() => {
  "use strict";
  if (window.__fastdmLoaded) return;
  window.__fastdmLoaded = true;
  const api = globalThis.browser ?? globalThis.chrome;
  let enabled = true;
  let size = "logo"; // logo | small | normal

  function norm(v) { return v === "icon" || !v ? "logo" : v; }

  function applySize() {
    if (btn) btn.className = (btn.classList.contains("busy") ? "busy " : "") + "sz-" + size;
    if (current && host && host.style.display !== "none") place(current);
  }

  try {
    api.storage.local.get({ videoButton: true, videoButtonSize: "logo" }).then((s) => {
      enabled = s.videoButton !== false;
      size = norm(s.videoButtonSize);
      applySize();
    });
    api.storage.onChanged.addListener((c, area) => {
      if (area !== "local") return;
      if (c.videoButton) {
        enabled = c.videoButton.newValue !== false;
        if (!enabled) hide();
      }
      if (c.videoButtonSize) {
        size = norm(c.videoButtonSize.newValue);
        applySize();
      }
    });
  } catch (e) { /* ignore */ }

  // ------------------------------------------------ Alt+click = browser download
  document.addEventListener("click", (e) => {
    if (!e.altKey) return;
    const a = e.target.closest && e.target.closest("a[href]");
    if (a) api.runtime.sendMessage({ type: "bypass" }).catch?.(() => {});
  }, true);

  // ---------------------------------------------------------- collect links
  function collect(selectionOnly) {
    const out = [];
    const seen = new Set();
    const sel = selectionOnly ? window.getSelection() : null;
    const add = (url, text) => {
      if (!url || !/^(https?|ftp):/i.test(url) || seen.has(url)) return;
      seen.add(url);
      out.push({ url, text: (text || "").replace(/\s+/g, " ").trim().slice(0, 140) });
    };
    for (const a of document.querySelectorAll("a[href]")) {
      if (sel && !sel.containsNode(a, true)) continue;
      add(a.href, a.download || a.textContent || a.title);
    }
    if (!selectionOnly) {
      for (const m of document.querySelectorAll("video[src], audio[src], source[src]")) add(m.src, "media");
    }
    return out;
  }

  api.runtime.onMessage.addListener((msg, sender, sendResponse) => {
    if (msg && msg.type === "collectLinks") {
      sendResponse({ links: collect(!!msg.selection) });
    }
    return false;
  });

  // ------------------------------------------------------------ video button
  let host = null;
  let btn = null;
  let current = null;
  let hideTimer = 0;
  let overButton = false;

  function build() {
    if (host) return;
    host = document.createElement("fastdm-video-button");
    host.style.cssText = "all: initial; position: fixed; z-index: 2147483647; top: 0; left: 0; display: none;";
    const root = host.attachShadow({ mode: "closed" });
    root.innerHTML = `
      <style>
        button {
          all: initial; box-sizing: border-box; display: inline-flex; align-items: center; gap: 7px;
          height: 34px; padding: 0 14px 0 10px; border-radius: 17px; cursor: pointer;
          font: 600 13px/1 "Segoe UI", system-ui, -apple-system, Roboto, sans-serif; color: #fff;
          background: linear-gradient(135deg, #6d28d9, #a855f7);
          box-shadow: 0 6px 18px rgba(0,0,0,.35), inset 0 0 0 1px rgba(255,255,255,.18);
          transition: transform .12s ease, opacity .15s ease, filter .12s ease; opacity: .96;
        }
        button:hover { transform: translateY(-1px); filter: brightness(1.08); opacity: 1; }
        button:active { transform: translateY(0); }
        button.busy { filter: grayscale(.3) brightness(.9); }
        svg { width: 18px; height: 18px; flex: none; }
        .x { all: initial; margin-left: 6px; width: 18px; height: 18px; border-radius: 9px; display: inline-flex;
             align-items: center; justify-content: center; color: rgba(255,255,255,.8); font: 700 13px/1 sans-serif; cursor: pointer; }
        .x:hover { background: rgba(0,0,0,.2); color: #fff; }
        button.sz-small { height: 26px; padding: 0 9px 0 7px; border-radius: 13px; gap: 5px; font-size: 11.5px; }
        button.sz-small svg { width: 14px; height: 14px; }
        button.sz-small .x { margin-left: 3px; width: 14px; height: 14px; font-size: 11px; }
        .logo { display: inline-flex; align-items: center; justify-content: center; flex: none; }
        button.sz-logo { height: auto; padding: 0; background: none; box-shadow: none; gap: 3px; align-items: flex-start; opacity: 1; }
        button.sz-logo:hover { transform: none; filter: none; }
        button.sz-logo .logo { width: 30px; height: 30px; border-radius: 8px;
          background: linear-gradient(135deg, #6d28d9, #a855f7);
          box-shadow: 0 4px 12px rgba(0,0,0,.35), inset 0 0 0 1px rgba(255,255,255,.2); transition: transform .12s ease, filter .12s ease; }
        button.sz-logo .logo:hover { transform: translateY(-1px); filter: brightness(1.1); }
        button.sz-logo svg { width: 18px; height: 18px; }
        button.sz-logo .t { display: none; }
        button.sz-logo .x { margin: 0; width: 15px; height: 15px; border-radius: 8px; font-size: 11px;
          background: rgba(15,23,42,.75); color: #fff; box-shadow: 0 1px 4px rgba(0,0,0,.4); }
        button.sz-logo .x:hover { background: rgba(220,38,38,.9); }
        button.sz-logo.busy .logo { filter: grayscale(.4) brightness(.85); }
      </style>
      <button class="sz-logo" title="Download this video with QDM">
        <span class="logo"><svg viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round">
          <path d="M12 4v10"/><path d="M7.5 10.5 12 15l4.5-4.5"/><path d="M5 16.5v1.5a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-1.5"/>
        </svg></span>
        <span class="t">Download</span>
        <span class="x" title="Hide">×</span>
      </button>`;
    btn = root.querySelector("button");
    btn.className = "sz-" + size;
    const label = root.querySelector(".t");
    root.querySelector(".x").addEventListener("click", (e) => {
      e.stopPropagation();
      e.preventDefault();
      if (current) current.__fastdmHidden = true;
      hide();
    });
    btn.addEventListener("mouseenter", () => { overButton = true; clearTimeout(hideTimer); });
    btn.addEventListener("mouseleave", () => { overButton = false; scheduleHide(); });
    btn.addEventListener("click", async (e) => {
      e.stopPropagation();
      e.preventDefault();
      if (!current) return;
      btn.classList.add("busy");
      label.textContent = "Sending to QDM…";
      const src = current.currentSrc || current.src || "";
      const pageUrl = videoPageUrl(current);
      let res = null;
      try {
        res = await api.runtime.sendMessage({ type: "video", src, pageUrl, title: document.title });
      } catch (err) { /* ignore */ }
      label.textContent = res && res.ok ? "Sent to QDM ✓" : (res && res.reason === "not-running" ? "Start QDM first" : "Could not send");
      setTimeout(() => { label.textContent = "Download"; btn.classList.remove("busy"); }, 2200);
    });
    (document.documentElement || document.body).appendChild(host);
  }

  // On YouTube feeds/hover previews location.href is not the video's page: use the nearest watch link.
  function videoPageUrl(v) {
    try {
      if (/(^|\.)youtube\.com$/.test(location.hostname)) {
        if (/^\/(watch|shorts\/)/.test(location.pathname)) return location.href;
        const a = v.closest("a[href*='/watch?v='], a[href*='/shorts/']") ||
          v.closest("ytd-rich-item-renderer, ytd-video-renderer, ytd-grid-video-renderer, ytd-compact-video-renderer, ytd-reel-video-renderer")
            ?.querySelector("a[href*='/watch?v='], a[href*='/shorts/']");
        if (a) return new URL(a.getAttribute("href"), location.href).href;
      }
      // Facebook / Instagram / TikTok feeds: the address bar often still shows the page (or an older
      // video), so use the post's own link next to this video when there is one.
      const host = location.hostname;
      let pat = null;
      if (/(^|\.)(facebook\.com|fb\.watch)$/.test(host)) {
        if (/^\/(reel|watch|[^/]+\/videos)\b/.test(location.pathname) && isMainVideo(v)) return location.href;
        pat = /\/(reel|videos)\/\d+|\/watch\/?\?v=\d+|\/share\/(v|r)\/|story_fbid=|\/posts\//;
      } else if (/(^|\.)instagram\.com$/.test(host)) {
        if (/^\/(reel|reels|p|stories)\//.test(location.pathname) && isMainVideo(v)) return location.href;
        pat = /\/(reel|reels|p)\/[\w-]+/;
      } else if (/(^|\.)tiktok\.com$/.test(host)) {
        if (/\/video\/\d+/.test(location.pathname) && isMainVideo(v)) return location.href;
        pat = /\/video\/\d+/;
      }
      if (pat) {
        let el = v;
        for (let i = 0; i < 25 && el; i++, el = el.parentElement) {
          const role = el.getAttribute && el.getAttribute("role");
          if (role === "feed" || role === "main") break; // gone past this post: links here belong to others
          const links = el.querySelectorAll ? el.querySelectorAll("a[href]") : [];
          for (const a of links) {
            const href = a.getAttribute("href") || "";
            if (pat.test(href)) return new URL(href, location.href).href;
          }
          if (role === "article" || role === "dialog") break; // the whole post was searched
        }
      }
    } catch (e) { /* ignore */ }
    return location.href;
  }

  // the biggest playing video on the page (the one a video page is about)
  function isMainVideo(v) {
    const vids = [...document.querySelectorAll("video")].filter((x) => x.getBoundingClientRect().width > 0);
    if (vids.length <= 1) return true;
    const area = (x) => { const r = x.getBoundingClientRect(); return r.width * r.height; };
    return vids.every((x) => x === v || area(x) <= area(v) * 1.05);
  }

  function place(v) {
    const r = v.getBoundingClientRect();
    if (r.width < 220 || r.height < 120 || r.bottom < 0 || r.top > innerHeight) {
      hide();
      return;
    }
    build();
    host.style.display = "block";
    const w = host.getBoundingClientRect().width || 200;
    const top = Math.max(6, r.top + 10);
    const left = Math.min(innerWidth - w - 8, Math.max(6, r.right - w - 10));
    host.style.top = `${top}px`;
    host.style.left = `${left}px`;
  }

  function hide() {
    if (host) host.style.display = "none";
    current = null;
  }

  function scheduleHide() {
    clearTimeout(hideTimer);
    hideTimer = setTimeout(() => { if (!overButton) hide(); }, 2500);
  }

  function videoAt(x, y) {
    let best = null;
    for (const v of document.querySelectorAll("video")) {
      if (v.__fastdmHidden) continue;
      const r = v.getBoundingClientRect();
      if (x >= r.left && x <= r.right && y >= r.top && y <= r.bottom && r.width >= 220 && r.height >= 120) {
        if (!best || r.width * r.height > best.r.width * best.r.height) best = { v, r };
      }
    }
    return best ? best.v : null;
  }

  let lastMove = 0;
  document.addEventListener("mousemove", (e) => {
    if (!enabled) return;
    const now = Date.now();
    if (now - lastMove < 120) return;
    lastMove = now;
    const v = videoAt(e.clientX, e.clientY);
    if (v) {
      current = v;
      place(v);
      scheduleHide();
    }
  }, { passive: true, capture: true });

  document.addEventListener("play", (e) => {
    if (!enabled || !(e.target instanceof HTMLVideoElement) || e.target.__fastdmHidden) return;
    current = e.target;
    place(current);
    scheduleHide();
  }, true);

  window.addEventListener("scroll", () => { if (current && host && host.style.display !== "none") place(current); }, { passive: true, capture: true });
  window.addEventListener("resize", () => { if (current) place(current); }, { passive: true });
  document.addEventListener("fullscreenchange", () => {
    // keep the button inside the fullscreen element so it stays visible
    if (!host) return;
    const fs = document.fullscreenElement;
    (fs && fs.tagName !== "VIDEO" ? fs : document.documentElement).appendChild(host);
  });
})();
