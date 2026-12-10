"""پردازش تصویرهای آپلودی: پس‌زمینهٔ قالب و امضا/مهر."""
import io
import secrets

from django.core.files.base import ContentFile
from PIL import Image, ImageOps

MAX_BG_BYTES = 10 * 1024 * 1024
MAX_BG_PIXELS = 40_000_000
MIN_BG_SIDE = 300
MAX_BG_LONG_SIDE = 3508          # A4 با ۳۰۰dpi؛ بزرگ‌تر از این فقط رندر را کند می‌کند
MAX_SIG_BYTES = 5 * 1024 * 1024
ALLOWED_FORMATS = {"PNG", "JPEG", "WEBP"}


class ImageProblem(ValueError):
    """پیام فارسی قابل‌نمایش به کاربر."""


def _open(f, max_bytes):
    if f.size > max_bytes:
        raise ImageProblem(f"حجم تصویر نباید بیشتر از {max_bytes // (1024 * 1024)} مگابایت باشد.")
    try:
        f.seek(0)
        im = Image.open(f)
        fmt = im.format
        im.verify()
    except Exception:  # noqa: BLE001
        raise ImageProblem("فایل انتخاب‌شده تصویر معتبری نیست.") from None
    if fmt not in ALLOWED_FORMATS:
        raise ImageProblem("فرمت تصویر باید PNG، JPG یا WEBP باشد.")
    f.seek(0)
    im = Image.open(f)
    im.load()
    return ImageOps.exif_transpose(im), fmt


def process_background(f):
    """خروجی: (ContentFile, عرض، ارتفاع). تصویر روی سفید تخت می‌شود و ضلع بلند حداکثر ۳۵۰۸ پیکسل."""
    im, fmt = _open(f, MAX_BG_BYTES)
    w, h = im.size
    if min(w, h) < MIN_BG_SIDE:
        raise ImageProblem("ابعاد تصویر خیلی کوچک است (حداقل ۳۰۰ پیکسل).")
    if w * h > MAX_BG_PIXELS:
        raise ImageProblem("ابعاد تصویر خیلی بزرگ است.")
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        base = Image.new("RGB", im.size, "white")
        base.paste(im, mask=im.getchannel("A"))
        im = base
    else:
        im = im.convert("RGB")
    long_side = max(im.size)
    if long_side > MAX_BG_LONG_SIDE:
        ratio = MAX_BG_LONG_SIDE / long_side
        im = im.resize((max(1, int(im.width * ratio)), max(1, int(im.height * ratio))), Image.LANCZOS)
    buf = io.BytesIO()
    if fmt == "PNG":
        im.save(buf, format="PNG", optimize=True)
        ext = "png"
    else:
        im.save(buf, format="JPEG", quality=93, subsampling=0)
        ext = "jpg"
    return ContentFile(buf.getvalue(), name=f"{secrets.token_hex(12)}.{ext}"), im.width, im.height


def process_signature(f, remove_white=True, max_side=1000):
    """
    امضا/مهر → PNG شفاف. اگر تصویر خودش شفافیت نداشته باشد و remove_white روشن باشد،
    زمینهٔ سفید/روشن (اسکن یا عکس) حذف می‌شود و حاشیهٔ اضافه بریده می‌شود.
    """
    im, _ = _open(f, MAX_SIG_BYTES)
    im = im.convert("RGBA")
    alpha = im.getchannel("A")
    has_alpha = alpha.getextrema()[0] < 250
    if not has_alpha and remove_white:
        gray = im.convert("L")
        alpha = gray.point(lambda g: 0 if g >= 232 else min(255, int((232 - g) * 255 / 140)))
        im.putalpha(alpha)
    bbox = im.getchannel("A").point(lambda a: 255 if a > 24 else 0).getbbox()
    if bbox:
        pad = max(2, int(max(im.size) * 0.01))
        im = im.crop((max(0, bbox[0] - pad), max(0, bbox[1] - pad), min(im.width, bbox[2] + pad), min(im.height, bbox[3] + pad)))
    if max(im.size) > max_side:
        ratio = max_side / max(im.size)
        im = im.resize((max(1, int(im.width * ratio)), max(1, int(im.height * ratio))), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, format="PNG", optimize=True)
    return ContentFile(buf.getvalue(), name=f"{secrets.token_hex(12)}.png")
