"""
نسخه‌های کوچک (WebP) از تصویر شاخص برای کاهش حجم صفحه‌ها.

* فایل اصلی دست‌نخورده می‌ماند و هنوز `src` همهٔ تصویرها است (اگر نسخهٔ کوچک نبود یا مرورگر srcset را نشناخت).
* کنار هر تصویر اصلی سه نسخه ساخته می‌شود: `<نام>.w400.webp` و `.w800.webp` و `.w1200.webp`؛ هیچ‌وقت بزرگ‌تر
  از اندازهٔ اصلی نمی‌شوند و نسبت تصویر عوض نمی‌شود (پس برش object-fit و ظاهر کارت‌ها همان قبل است).
* با ذخیرهٔ رکورد (بعد از commit) ساخته می‌شوند؛ برای تصویرهای قدیمی: `python manage.py make_image_variants`.
* با پاک‌شدن یا جایگزین‌شدن فایل اصلی، نسخه‌هایش هم پاک می‌شوند و «فایل بلااستفاده» حساب نمی‌شوند.
* هر خطایی بی‌صدا نادیده گرفته می‌شود؛ ذخیرهٔ رکورد هرگز به‌خاطر ساخت نسخهٔ کوچک شکست نمی‌خورد.
"""
import io
import logging
import re

from django.core.cache import cache

logger = logging.getLogger(__name__)

VARIANT_WIDTHS = (400, 800, 1200)
WEBP_QUALITY = 80
_VARIANT_RE = re.compile(r"^(?P<base>.+)\.w(?:%s)\.webp$" % "|".join(str(w) for w in VARIANT_WIDTHS))
_MAX_PIXELS = 60_000_000   # سقف ایمنی؛ بزرگ‌تر از این رمزگشایی نمی‌شود


def variant_name(name: str, width: int) -> str:
    return f"{name}.w{width}.webp"


def base_name_of_variant(name: str):
    """اگر `name` نام یک نسخهٔ کوچک باشد، نام فایل اصلی‌اش را برمی‌گرداند، وگرنه None."""
    m = _VARIANT_RE.match(name or "")
    return m.group("base") if m else None


def _exists_key(name):
    return f"imgv:{name}"


def has_variants(storage, name: str) -> bool:
    """آیا نسخه‌های کوچک این فایل ساخته شده‌اند؟ (نتیجه چند دقیقه کش می‌شود تا هر رندر به دیسک نرود)."""
    if not name:
        return False
    key = _exists_key(name)
    hit = cache.get(key)
    if hit is None:
        try:
            hit = all(storage.exists(variant_name(name, w)) for w in VARIANT_WIDTHS)
        except Exception:  # noqa: BLE001
            hit = False
        cache.set(key, hit, 600 if not hit else 3600)
    return hit


def ensure_variants(fieldfile) -> bool:
    """نسخه‌های کوچک را (اگر نیستند) می‌سازد. True یعنی همه موجودند."""
    name = getattr(fieldfile, "name", "") or ""
    if not name:
        return False
    storage = fieldfile.storage
    try:
        if all(storage.exists(variant_name(name, w)) for w in VARIANT_WIDTHS):
            cache.set(_exists_key(name), True, 3600)
            return True
        from PIL import Image, ImageOps

        Image.MAX_IMAGE_PIXELS = max(Image.MAX_IMAGE_PIXELS or 0, _MAX_PIXELS)
        with storage.open(name, "rb") as fh:
            with Image.open(fh) as im:
                if getattr(im, "n_frames", 1) > 1:        # GIF/WebP متحرک را دست نمی‌زنیم
                    return False
                im.load()
                im = ImageOps.exif_transpose(im)
                if im.mode not in ("RGB", "RGBA"):
                    im = im.convert("RGBA" if "transparency" in im.info or im.mode in ("LA", "PA") else "RGB")
                src_w, src_h = im.size
                if src_w < 2 or src_h < 2:
                    return False
                for w in VARIANT_WIDTHS:
                    vname = variant_name(name, w)
                    if storage.exists(vname):
                        continue
                    tw = min(w, src_w)                      # هرگز بزرگ‌تر از اصل نشود
                    th = max(1, round(src_h * tw / src_w))
                    small = im if tw == src_w else im.resize((tw, th), Image.LANCZOS)
                    buf = io.BytesIO()
                    small.save(buf, format="WEBP", quality=WEBP_QUALITY, method=4)
                    buf.seek(0)
                    from django.core.files.base import ContentFile

                    saved = storage.save(vname, ContentFile(buf.getvalue()))
                    if saved != vname:                      # نام باید دقیقاً قابل‌پیش‌بینی باشد
                        storage.delete(saved)
                        return False
        cache.set(_exists_key(name), True, 3600)
        return True
    except Exception:  # noqa: BLE001
        logger.warning("could not build image variants for %s", name, exc_info=True)
        return False


def delete_variants(storage, name: str):
    """نسخه‌های کوچک یک فایل را پاک می‌کند (بی‌خطا)."""
    if not name:
        return
    for w in VARIANT_WIDTHS:
        try:
            storage.delete(variant_name(name, w))
        except Exception:  # noqa: BLE001
            logger.warning("could not delete image variant %s", variant_name(name, w), exc_info=True)
    cache.delete(_exists_key(name))
