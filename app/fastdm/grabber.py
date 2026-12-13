"""Site Grabber: crawl web pages and collect links to files (like IDM's grabber)."""
from __future__ import annotations

import threading
from collections import deque
from html.parser import HTMLParser
from urllib.parse import urldefrag, urljoin, urlparse

from .config import category_for, file_ext
from .netutil import DEFAULT_UA, make_session

PAGE_EXTS = {"", "html", "htm", "php", "asp", "aspx", "jsp", "shtml", "cgi", "xhtml"}


class _LinkParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links: list[tuple[str, str]] = []
        self._a = None
        self._text = []
        self.base = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "base" and a.get("href"):
            self.base = a["href"]
        if tag == "a" and a.get("href"):
            self._a = a["href"]
            self._text = []
        for key in ("src", "data-src") if tag in ("img", "video", "audio", "source", "embed", "iframe") else ():
            if a.get(key):
                self.links.append((a[key], tag))
        if tag == "link" and a.get("href") and "stylesheet" not in (a.get("rel") or ""):
            self.links.append((a["href"], ""))

    def handle_data(self, data):
        if self._a is not None:
            self._text.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self._a is not None:
            self.links.append((self._a, " ".join("".join(self._text).split())[:140]))
            self._a = None


def same_site(a: str, b: str) -> bool:
    ha = (urlparse(a).hostname or "").removeprefix("www.")
    hb = (urlparse(b).hostname or "").removeprefix("www.")
    return ha == hb or ha.endswith("." + hb) or hb.endswith("." + ha)


class Grabber:
    def __init__(self, settings, start_url, depth=1, stay_on_site=True, max_pages=150, categories=None, exts=None,
                 cookies=None):
        self.settings = settings
        self.start = start_url
        self.depth = depth
        self.stay = stay_on_site
        self.max_pages = max_pages
        self.categories = set(categories or [])
        self.exts = {e.lower().strip(". ") for e in (exts or []) if e.strip()}
        self.stop_event = threading.Event()
        self.pages = 0
        self.files: dict[str, dict] = {}
        self.current = ""
        self.cookies = cookies or []

    def wanted(self, url) -> bool:
        ext = file_ext(urlparse(url).path)
        if not ext or ext in PAGE_EXTS:
            return False
        if self.exts and ext in self.exts:
            return True
        return category_for(urlparse(url).path) in self.categories

    def run(self):
        sess = make_session(self.settings)
        sess.headers["User-Agent"] = self.settings.get("user_agent") or DEFAULT_UA
        seen = {urldefrag(self.start)[0]}
        q = deque([(self.start, 0)])
        try:
            while q and not self.stop_event.is_set() and self.pages < self.max_pages:
                url, d = q.popleft()
                self.current = url
                try:
                    r = sess.get(url, timeout=20, stream=True)
                    ctype = (r.headers.get("Content-Type") or "").lower()
                    if "html" not in ctype:
                        r.close()
                        continue
                    body = r.raw.read(3 * 1024 * 1024, decode_content=True)
                    r.close()
                    html = body.decode(r.encoding or "utf-8", "replace")
                except Exception:
                    continue
                self.pages += 1
                p = _LinkParser()
                try:
                    p.feed(html)
                except Exception:
                    pass
                base = urljoin(r.url, p.base) if p.base else r.url
                for href, text in p.links:
                    if href.startswith(("javascript:", "mailto:", "tel:", "data:", "#")):
                        continue
                    full = urldefrag(urljoin(base, href.strip()))[0]
                    if not full.startswith(("http://", "https://", "ftp://")):
                        continue
                    if self.wanted(full):
                        if full not in self.files:
                            self.files[full] = {"url": full, "text": text, "referer": url}
                        continue
                    ext = file_ext(urlparse(full).path)
                    if d < self.depth and ext in PAGE_EXTS and full not in seen:
                        if self.stay and not same_site(full, self.start):
                            continue
                        seen.add(full)
                        q.append((full, d + 1))
        finally:
            sess.close()
        return list(self.files.values())
