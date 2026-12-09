import os
import re
import uuid

from django.utils import timezone
from django.utils.text import slugify

_FA_MAP = {
    "ا": "a", "آ": "a", "أ": "a", "إ": "e", "ب": "b", "پ": "p", "ت": "t", "ث": "s", "ج": "j", "چ": "ch",
    "ح": "h", "خ": "kh", "د": "d", "ذ": "z", "ر": "r", "ز": "z", "ژ": "zh", "س": "s", "ش": "sh", "ص": "s",
    "ض": "z", "ط": "t", "ظ": "z", "ع": "a", "غ": "gh", "ف": "f", "ق": "gh", "ک": "k", "ك": "k", "گ": "g",
    "ل": "l", "م": "m", "ن": "n", "و": "v", "ؤ": "v", "ه": "h", "ة": "h", "ی": "i", "ي": "i", "ئ": "i",
    "ء": "", "ّ": "", "َ": "", "ُ": "", "ِ": "", "ً": "", "ٌ": "", "ٍ": "", "‌": "-",
}
_DIGITS = {ord(c): str(i) for i, c in enumerate("۰۱۲۳۴۵۶۷۸۹")} | {ord(c): str(i) for i, c in enumerate("٠١٢٣٤٥٦٧٨٩")}


def slugify_fa(value):
    """
    اسلاگ فقط-ASCII؛ حروف فارسی را آوانگاری ساده می‌کند (مثلاً «اخبار مهم» → akhbar-mhm).
    این فقط جایگزین خودکار است؛ برای URL مفهومی، مدیر باید اسلاگ انگلیسی معنادار بنویسد.
    """
    text = str(value or "").translate(_DIGITS)
    text = "".join(_FA_MAP.get(ch, ch) for ch in text)
    return slugify(text)


def normalize_fa(text):
    """یکسان‌سازی «ي/ك» عربی با «ی/ک» فارسی برای جستجو."""
    return str(text or "").replace("ي", "ی").replace("ك", "ک").strip()


def upload_to_uuid(instance, filename):
    """
    مسیر ذخیرهٔ امن فایل‌ها: نام اصلی (که می‌تواند مخرب/تکراری باشد) دور ریخته می‌شود.
    خروجی: <app>/<model>/<سال>/<ماه>/<uuid>.<ext>
    """
    ext = os.path.splitext(filename)[1].lower()
    ext = re.sub(r"[^.a-z0-9]", "", ext)[:10]
    now = timezone.now()
    meta = instance._meta
    return f"{meta.app_label}/{meta.model_name}/{now:%Y/%m}/{uuid.uuid4().hex}{ext}"


def generate_unique_slug(instance, value, queryset=None):
    """اسلاگ یونیکد یکتا می‌سازد (در صورت تکراری‌بودن: -2، -3، ...)."""
    max_length = instance._meta.get_field("slug").max_length
    base = slugify_fa(value)[: max_length - 10].strip("-")
    base = base or uuid.uuid4().hex[:8]
    qs = queryset if queryset is not None else type(instance)._base_manager.all()
    if instance.pk:
        qs = qs.exclude(pk=instance.pk)
    slug, n = base, 2
    while qs.filter(slug=slug).exists():
        slug = f"{base}-{n}"
        n += 1
    return slug
