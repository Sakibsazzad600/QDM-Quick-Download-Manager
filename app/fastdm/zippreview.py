"""ZIP preview: list a remote ZIP's contents and extract single files with Range requests."""
from __future__ import annotations

import os
import struct
import zlib
from dataclasses import dataclass

from .netutil import make_session, request_auth, request_headers, sanitize_filename

EOCD_SIG = b"PK\x05\x06"
ZIP64_LOC_SIG = b"PK\x06\x07"
ZIP64_EOCD_SIG = b"PK\x06\x06"
CD_SIG = b"PK\x01\x02"
LOCAL_SIG = b"PK\x03\x04"


@dataclass
class ZipEntry:
    name: str
    compressed: int
    size: int
    method: int
    offset: int
    is_dir: bool
    encrypted: bool


class RemoteZip:
    def __init__(self, item, settings, size: int):
        self.item = item
        self.settings = settings
        self.size = size
        self.session = make_session(settings, item)
        self.headers = request_headers(settings, item)
        self.auth = request_auth(settings, item)

    def close(self):
        self.session.close()

    def _range(self, start, end) -> bytes:
        h = dict(self.headers)
        h["Range"] = f"bytes={start}-{end}"
        r = self.session.get(self.item.url, headers=h, auth=self.auth, timeout=30)
        if r.status_code != 206:
            raise RuntimeError("This server does not allow previewing (no range support)")
        return r.content

    def entries(self) -> list[ZipEntry]:
        tail_len = min(self.size, 66000)
        tail = self._range(self.size - tail_len, self.size - 1)
        pos = tail.rfind(EOCD_SIG)
        if pos < 0:
            raise RuntimeError("Not a ZIP file (or it is damaged)")
        (_, _, _, _, count, cd_size, cd_off, _) = struct.unpack("<4sHHHHIIH", tail[pos:pos + 22])
        if cd_off == 0xFFFFFFFF or count == 0xFFFF:
            loc = tail.rfind(ZIP64_LOC_SIG, 0, pos)
            if loc >= 0:
                z64_off = struct.unpack("<Q", tail[loc + 8:loc + 16])[0]
                rec = self._range(z64_off, z64_off + 55)
                if rec[:4] == ZIP64_EOCD_SIG:
                    count, cd_size, cd_off = struct.unpack("<QQQ", rec[32:56])
        cd = self._range(cd_off, cd_off + cd_size - 1)
        out = []
        p = 0
        while p + 46 <= len(cd) and cd[p:p + 4] == CD_SIG:
            (flags, method) = struct.unpack("<HH", cd[p + 8:p + 12])
            comp, size = struct.unpack("<II", cd[p + 20:p + 28])
            nlen, elen, clen = struct.unpack("<HHH", cd[p + 28:p + 34])
            off = struct.unpack("<I", cd[p + 42:p + 46])[0]
            raw = cd[p + 46:p + 46 + nlen]
            name = raw.decode("utf-8" if flags & 0x800 else "cp437", "replace")
            extra = cd[p + 46 + nlen:p + 46 + nlen + elen]
            if 0xFFFFFFFF in (comp, size, off):
                q = 0
                while q + 4 <= len(extra):
                    hid, hlen = struct.unpack("<HH", extra[q:q + 4])
                    if hid == 1:
                        vals = extra[q + 4:q + 4 + hlen]
                        i = 0
                        if size == 0xFFFFFFFF:
                            size = struct.unpack("<Q", vals[i:i + 8])[0]
                            i += 8
                        if comp == 0xFFFFFFFF:
                            comp = struct.unpack("<Q", vals[i:i + 8])[0]
                            i += 8
                        if off == 0xFFFFFFFF:
                            off = struct.unpack("<Q", vals[i:i + 8])[0]
                        break
                    q += 4 + hlen
            out.append(ZipEntry(name, comp, size, method, off, name.endswith("/"), bool(flags & 1)))
            p += 46 + nlen + elen + clen
        return out

    def extract(self, entry: ZipEntry, folder: str, keep_paths=True) -> str:
        if entry.is_dir:
            return ""
        if entry.encrypted:
            raise RuntimeError(f"{entry.name} is password protected")
        if entry.method not in (0, 8):
            raise RuntimeError(f"{entry.name}: compression method {entry.method} is not supported for preview")
        head = self._range(entry.offset, entry.offset + 29)
        if head[:4] != LOCAL_SIG:
            raise RuntimeError("Damaged ZIP entry")
        nlen, elen = struct.unpack("<HH", head[26:30])
        start = entry.offset + 30 + nlen + elen
        parts = [p for p in entry.name.replace("\\", "/").split("/") if p not in ("", ".", "..")]
        rel = os.path.join(*[sanitize_filename(p) for p in parts]) if keep_paths else sanitize_filename(parts[-1])
        dest = os.path.join(folder, rel)
        os.makedirs(os.path.dirname(dest) or folder, exist_ok=True)
        h = dict(self.headers)
        h["Range"] = f"bytes={start}-{start + entry.compressed - 1}" if entry.compressed else "bytes=0-0"
        dec = zlib.decompressobj(-15) if entry.method == 8 else None
        if entry.compressed == 0:
            open(dest, "wb").close()
            return dest
        with self.session.get(self.item.url, headers=h, auth=self.auth, stream=True, timeout=30) as r:
            if r.status_code != 206:
                raise RuntimeError("Server refused the range request")
            with open(dest, "wb") as f:
                for chunk in r.iter_content(256 * 1024):
                    f.write(dec.decompress(chunk) if dec else chunk)
                if dec:
                    f.write(dec.flush())
        return dest
