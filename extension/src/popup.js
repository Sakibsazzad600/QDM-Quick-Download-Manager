"use strict";
const api = globalThis.browser ?? globalThis.chrome;
const $ = (id) => document.getElementById(id);
let tabId = null;

function human(n) {
  if (!n || n <= 0) return "";
  const u = ["B", "KB", "MB", "GB"];
  let i = 0;
  while (n >= 1024 && i < u.length - 1) { n /= 1024; i++; }
  return `${n.toFixed(n < 10 && i ? 1 : 0)} ${u[i]}`;
}

function toast(text) {
  const t = document.createElement("div");
  t.className = "toast";
  t.textContent = text;
  document.body.appendChild(t);
  setTimeout(() => t.remove(), 2200);
}

function setStatus(app) {
  const s = $("status");
  s.className = "status " + (app ? "ok" : "bad");
  s.querySelector("span").textContent = app ? `Connected to FastDM ${app.version}` : "FastDM app is not running";
  $("startApp").hidden = !!app;
}

$("startApp").addEventListener("click", async () => {
  $("startApp").disabled = true;
  $("startApp").textContent = "Starting…";
  const r = await api.runtime.sendMessage({ type: "startApp" });
  $("startApp").disabled = false;
  $("startApp").textContent = "Start FastDM";
  if (!r || !r.app) toast("Could not start FastDM. Open it once from the Start menu.");
  load();
});

function renderMedia(list) {
  const box = $("media");
  box.textContent = "";
  $("count").textContent = list.length;
  if (!list.length) {
    const e = document.createElement("div");
    e.className = "empty";
    e.textContent = "Play a video on this page – FastDM will find it.";
    box.appendChild(e);
    return;
  }
  for (const m of list.slice().reverse()) {
    const row = document.createElement("div");
    row.className = "item";
    const tag = document.createElement("span");
    tag.className = "tag";
    tag.textContent = m.type === "hls" ? "HLS" : m.type === "dash" ? "DASH" : (m.ct || m.type).split("/").pop().slice(0, 5);
    const meta = document.createElement("div");
    meta.className = "meta";
    const name = document.createElement("div");
    name.className = "name";
    name.textContent = m.name || m.url;
    name.title = m.url;
    const sub = document.createElement("div");
    sub.className = "sub";
    sub.textContent = [m.type === "hls" || m.type === "dash" ? "Stream" : "Video file", human(m.size)].filter(Boolean).join(" • ");
    meta.append(name, sub);
    const b = document.createElement("button");
    b.className = "btn small primary";
    b.textContent = "Download";
    b.addEventListener("click", async () => {
      const r = await api.runtime.sendMessage({ type: "downloadMedia", tabId, url: m.url, mediaType: m.type });
      toast(r && r.ok ? "Sent to FastDM" : "FastDM is not running");
    });
    row.append(tag, meta, b);
    box.appendChild(row);
  }
}

async function load() {
  const [tab] = await api.tabs.query({ active: true, currentWindow: true });
  tabId = tab ? tab.id : null;
  const st = await api.runtime.sendMessage({ type: "status", tabId });
  setStatus(st && st.app);
  const s = (st && st.settings) || {};
  $("enabled").checked = s.enabled !== false;
  $("videoButton").checked = s.videoButton !== false;
  $("videoButtonSize").value = (!s.videoButtonSize || s.videoButtonSize === "icon") ? "logo" : s.videoButtonSize;
  $("port").value = s.port || 9614;
  renderMedia((st && st.media) || []);
}

$("enabled").addEventListener("change", (e) => api.storage.local.set({ enabled: e.target.checked }));
$("videoButton").addEventListener("change", (e) => api.storage.local.set({ videoButton: e.target.checked }));
$("videoButtonSize").addEventListener("change", (e) => api.storage.local.set({ videoButtonSize: e.target.value }));
$("port").addEventListener("change", (e) => {
  const v = parseInt(e.target.value, 10);
  if (v >= 1024 && v <= 65535) api.storage.local.set({ port: v }).then(load);
});
$("page").addEventListener("click", async () => {
  const r = await api.runtime.sendMessage({ type: "downloadPage", tabId });
  toast(r && r.ok ? "Sent to FastDM" : "FastDM is not running");
});
$("links").addEventListener("click", async () => {
  const r = await api.runtime.sendMessage({ type: "allLinks", tabId });
  toast(r && r.ok ? `Sent ${r.count} links to FastDM` : (r && r.reason === "no-links" ? "No links found" : "FastDM is not running"));
});
load();
