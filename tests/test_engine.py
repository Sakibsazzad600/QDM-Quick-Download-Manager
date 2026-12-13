import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
os.environ.setdefault("FASTDM_DATA_DIR", tempfile.mkdtemp())

from fastdm import models as M  # noqa: E402
from fastdm.config import Settings  # noqa: E402
from fastdm.engine import HttpDownloader  # noqa: E402
from fastdm.models import DownloadItem  # noqa: E402
from fastdm.netutil import RateLimiter, filename_from_cd, sanitize_filename  # noqa: E402

import range_server as rs  # noqa: E402


def wait(dl, timeout=60):
    end = time.time() + timeout
    while dl.is_alive() and time.time() < end:
        time.sleep(0.05)


class EngineTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = rs.serve()
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"
        cls.tmp = tempfile.mkdtemp()
        cls.settings = Settings(path=__import__("pathlib").Path(cls.tmp) / "s.json")
        cls.settings["proxy_mode"] = "none"
        cls.settings["download_dir"] = cls.tmp

    def setUp(self):
        rs.Handler.throttle = 0
        rs.Handler.fail_every = 0
        rs.Handler.no_range = set()

    def make(self, path, name=None):
        return DownloadItem(url=self.base + path, filename=name or "", folder=self.tmp)

    def test_segmented_download(self):
        data = rs.add_file("/big.bin", 9 * 1024 * 1024 + 123)
        item = self.make("/big.bin")
        dl = HttpDownloader(item, self.settings, RateLimiter())
        dl.start()
        wait(dl)
        self.assertEqual(item.status, M.COMPLETED, item.error)
        with open(item.filepath, "rb") as f:
            self.assertEqual(f.read(), data)
        self.assertEqual(item.filename, "big.bin")

    def test_pause_resume_and_dynamic_split(self):
        data = rs.add_file("/slow.bin", 6 * 1024 * 1024)
        rs.Handler.throttle = 1_500_000
        item = self.make("/slow.bin")
        item.connections = 4
        dl = HttpDownloader(item, self.settings, RateLimiter())
        dl.start()
        time.sleep(1.0)
        dl.stop()
        wait(dl)
        self.assertEqual(item.status, M.PAUSED)
        self.assertTrue(0 < item.downloaded < item.size)
        saved = DownloadItem.from_dict(item.to_dict())
        rs.Handler.throttle = 0
        dl2 = HttpDownloader(saved, self.settings, RateLimiter())
        dl2.start()
        wait(dl2)
        self.assertEqual(saved.status, M.COMPLETED, saved.error)
        with open(saved.filepath, "rb") as f:
            self.assertEqual(f.read(), data)

    def test_dynamic_split_creates_segments(self):
        rs.add_file("/split.bin", 8 * 1024 * 1024)
        rs.Handler.throttle = 4_000_000
        item = self.make("/split.bin")
        item.connections = 2
        dl = HttpDownloader(item, self.settings, RateLimiter())
        dl.start()
        wait(dl)
        self.assertEqual(item.status, M.COMPLETED, item.error)

    def test_retry_on_dropped_connections(self):
        data = rs.add_file("/flaky.bin", 3 * 1024 * 1024)
        rs.Handler.fail_every = 400_000
        item = self.make("/flaky.bin")
        dl = HttpDownloader(item, self.settings, RateLimiter())
        dl.start()
        wait(dl)
        self.assertEqual(item.status, M.COMPLETED, item.error)
        with open(item.filepath, "rb") as f:
            self.assertEqual(f.read(), data)

    def test_no_range_server(self):
        data = rs.add_file("/norange.bin", 2 * 1024 * 1024)
        rs.Handler.no_range = {"/norange.bin"}
        item = self.make("/norange.bin")
        dl = HttpDownloader(item, self.settings, RateLimiter())
        dl.start()
        wait(dl)
        self.assertEqual(item.status, M.COMPLETED, item.error)
        self.assertFalse(item.resumable)
        with open(item.filepath, "rb") as f:
            self.assertEqual(f.read(), data)

    def test_content_disposition_and_404(self):
        rs.add_file("/getcd", 100_000)
        item = self.make("/getcd")
        dl = HttpDownloader(item, self.settings, RateLimiter())
        dl.start()
        wait(dl)
        self.assertEqual(item.status, M.COMPLETED, item.error)
        self.assertEqual(item.filename, "বাংলা file.zip")
        bad = self.make("/missing.zip")
        dl = HttpDownloader(bad, self.settings, RateLimiter())
        dl.start()
        wait(dl)
        self.assertEqual(bad.status, M.ERROR)
        self.assertIn("404", bad.error)

    def test_speed_limit(self):
        rs.add_file("/lim.bin", 1024 * 1024)
        item = self.make("/lim.bin")
        lim = RateLimiter(512 * 1024)
        t0 = time.time()
        dl = HttpDownloader(item, self.settings, lim)
        dl.start()
        wait(dl)
        self.assertEqual(item.status, M.COMPLETED)
        self.assertGreater(time.time() - t0, 1.3)

    def test_helpers(self):
        self.assertEqual(filename_from_cd('attachment; filename="a b.pdf"'), "a b.pdf")
        self.assertEqual(sanitize_filename('a<b>:c?.txt'), "a_b__c_.txt")
        self.assertEqual(sanitize_filename("CON.txt"), "_CON.txt")


if __name__ == "__main__":
    unittest.main()


class ToolsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = rs.serve()
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"
        cls.tmp = tempfile.mkdtemp()
        cls.settings = Settings(path=__import__("pathlib").Path(cls.tmp) / "s.json")
        cls.settings["proxy_mode"] = "none"
        cls.settings["download_dir"] = cls.tmp

    def test_zip_preview(self):
        import io
        import zipfile

        from fastdm.zippreview import RemoteZip

        rs.Handler.no_range = set()
        buf = io.BytesIO()
        files = {"docs/readme.txt": b"hello " * 5000, "bin/data.bin": os.urandom(200_000), "empty.txt": b""}
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("docs/readme.txt", files["docs/readme.txt"], compress_type=zipfile.ZIP_DEFLATED)
            z.writestr("bin/data.bin", files["bin/data.bin"], compress_type=zipfile.ZIP_STORED)
            z.writestr("empty.txt", b"")
        rs.DATA["/arc.zip"] = buf.getvalue()
        item = DownloadItem(url=self.base + "/arc.zip", filename="arc.zip")
        rz = RemoteZip(item, self.settings, len(buf.getvalue()))
        entries = rz.entries()
        self.assertEqual(sorted(e.name for e in entries), sorted(files))
        out = tempfile.mkdtemp()
        for e in entries:
            p = rz.extract(e, out)
            with open(p, "rb") as f:
                self.assertEqual(f.read(), files[e.name])
        rz.close()

    def test_grabber(self):
        from fastdm.grabber import Grabber

        rs.DATA["/site/index.html"] = (
            b'<a href="page2.html">next</a> <a href="files/a.pdf">A</a> <a href="https://other.example/x.zip">x</a>'
            b'<img src="pic.jpg"> <a href="#top">top</a>'
        )
        rs.DATA["/site/page2.html"] = b'<a href="/site/files/b.mp4">B</a><a href="deep.html">deep</a>'
        rs.DATA["/site/deep.html"] = b'<a href="files/c.zip">C</a>'
        g = Grabber(self.settings, self.base + "/site/index.html", depth=1, categories=["Documents", "Video", "Compressed"])
        found = sorted(f["url"].rsplit("/", 1)[-1] for f in g.run())
        self.assertEqual(found, ["a.pdf", "b.mp4", "x.zip"])
        g2 = Grabber(self.settings, self.base + "/site/index.html", depth=2, categories=["Compressed"])
        self.assertIn("c.zip", [f["url"].rsplit("/", 1)[-1] for f in g2.run()])
