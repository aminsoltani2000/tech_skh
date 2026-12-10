"""رسم QR با segno (ماتریس) و Pillow؛ بدون وابستگی به تصویرسازِ خود کتابخانه تا روی هر اندازه تیز بماند."""
from functools import lru_cache

import segno
from PIL import Image, ImageDraw


@lru_cache(maxsize=256)
def qr_matrix(text: str):
    """ماتریس QR (تاپل از تاپل بولی) با سطح تصحیح خطای M."""
    qr = segno.make(text, error="m", micro=False)
    return tuple(tuple(bool(c) for c in row) for row in qr.matrix)


def draw_qr(img: Image.Image, text: str, cx: float, cy: float, side: int, color="#000000", plain=False):
    """QR را مربعی به ضلع `side` وسط (cx, cy) می‌کشد. با quiet-zone یک‌ماژولی روی زمینهٔ سفید (مگر plain)."""
    m = qr_matrix(text)
    n = len(m)
    quiet = 1
    total = n + 2 * quiet
    cell = max(1, side // total)
    size = cell * total
    left, top = int(round(cx - size / 2)), int(round(cy - size / 2))
    layer = Image.new("RGBA", (size, size), (255, 255, 255, 0 if plain else 255))
    d = ImageDraw.Draw(layer)
    for r, row in enumerate(m):
        for c, on in enumerate(row):
            if on:
                x0, y0 = (c + quiet) * cell, (r + quiet) * cell
                d.rectangle([x0, y0, x0 + cell - 1, y0 + cell - 1], fill=color)
    img.paste(layer, (left, top), layer)
