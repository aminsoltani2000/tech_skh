"""ساخت/یافتن «شخص» از روی نام تایپ‌شده (برای مدرس، نویسنده و ...) بدون نیاز به ثبت قبلی توسط مدیر."""
import re

from apps.core.utils import normalize_fa

from .models import Person

NAME_MAX = 100


def clean_name(value):
    """فاصله‌های اضافه و ی/ک عربی را یکدست می‌کند."""
    return re.sub(r"\s+", " ", normalize_fa(value)).strip()


def split_full_name(full_name):
    """«علی رضایی» → («علی»، «رضایی»)؛ آخرین کلمه فامیل است. اگر دو کلمه نباشد None."""
    parts = clean_name(full_name).split(" ")
    if len(parts) < 2:
        return None
    return " ".join(parts[:-1]), parts[-1]


def get_or_create_person(first_name, last_name):
    """اگر فردِ فعالِ هم‌نام هست همان را برمی‌گرداند (تکراری نمی‌سازد)، وگرنه می‌سازد."""
    first, last = clean_name(first_name), clean_name(last_name)
    person = Person.objects.filter(first_name=first, last_name=last, is_active=True).order_by("pk").first()
    return person or Person.objects.create(first_name=first, last_name=last)
