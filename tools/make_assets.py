"""Generate icons (app .ico, extension PNGs) and the completion sound.

Run:  python tools/make_assets.py
"""
import io
import math
import os
import struct
import sys
import wave

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "app"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image  # noqa: E402
from PySide6.QtCore import QBuffer, QIODevice  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication([])
from fastdm.ui.icons import LOGO_SVG, svg_pixmap  # noqa: E402


def png_bytes(size):
    pm = svg_pixmap(LOGO_SVG, size)
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    pm.save(buf, "PNG")
    return bytes(buf.data())


assets = os.path.join(ROOT, "app", "assets")
ext_icons = os.path.join(ROOT, "extension", "src", "icons")
os.makedirs(assets, exist_ok=True)
os.makedirs(ext_icons, exist_ok=True)

for s in (16, 32, 48, 128):
    with open(os.path.join(ext_icons, f"icon-{s}.png"), "wb") as f:
        f.write(png_bytes(s))
with open(os.path.join(assets, "logo-256.png"), "wb") as f:
    f.write(png_bytes(256))

big = Image.open(io.BytesIO(png_bytes(256))).convert("RGBA")
big.save(os.path.join(assets, "fastdm.ico"), sizes=[(16, 16), (20, 20), (24, 24), (32, 32), (40, 40), (48, 48), (64, 64), (128, 128), (256, 256)])

# installer side image (Inno Setup wizard) 164x314 and small 55x55
side = Image.new("RGB", (164, 314), (13, 17, 23))
logo = Image.open(io.BytesIO(png_bytes(96))).convert("RGBA")
side.paste(logo, (34, 90), logo)
side.save(os.path.join(assets, "wizard-side.bmp"))
small = Image.new("RGB", (55, 55), (255, 255, 255))
lg = Image.open(io.BytesIO(png_bytes(48))).convert("RGBA")
small.paste(lg, (3, 3), lg)
small.save(os.path.join(assets, "wizard-small.bmp"))

# soft two-note chime
rate = 44100
frames = bytearray()
for note, start, dur in ((880.0, 0.0, 0.35), (1318.5, 0.12, 0.5)):
    pass
total = int(rate * 0.65)
samples = [0.0] * total
for freq, start, dur in ((880.0, 0.0, 0.35), (1318.5, 0.12, 0.5)):
    s0 = int(start * rate)
    for i in range(int(dur * rate)):
        t = i / rate
        env = math.exp(-t * 7.5) * min(1.0, t * 300)
        val = env * (math.sin(2 * math.pi * freq * t) + 0.25 * math.sin(4 * math.pi * freq * t))
        if s0 + i < total:
            samples[s0 + i] += val * 0.32
with wave.open(os.path.join(assets, "complete.wav"), "wb") as w:
    w.setnchannels(1)
    w.setsampwidth(2)
    w.setframerate(rate)
    w.writeframes(b"".join(struct.pack("<h", int(max(-1, min(1, v)) * 32000)) for v in samples))
print("assets written")
