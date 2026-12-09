from django import template

from apps.core.jalali import to_persian_digits

register = template.Library()

ICONS = {
    "news": "news", "webinars": "video", "teacher-resources": "book", "educational-content": "layers",
    "educational-groups": "users", "organizations": "building", "question-bank": "help", "festivals": "award",
    "reports": "file", "pages": "doc",
}


@register.filter
def fa_num(value):
    """۱٬۲۳۴ — جداکنندهٔ هزارگان و رقم فارسی."""
    if value in (None, ""):
        return "—"
    try:
        n = float(value)
    except (TypeError, ValueError):
        return to_persian_digits(value)
    text = f"{int(n):,}" if n == int(n) else f"{n:,.1f}"
    return to_persian_digits(text.replace(",", "٬").replace(".", "٫"))


@register.filter
def fsize(value):
    """حجم فایل خوانا: ۱٫۲ مگابایت."""
    if value in (None, ""):
        return "—"
    n = float(value)
    for unit in ("بایت", "کیلوبایت", "مگابایت", "گیگابایت", "ترابایت"):
        if n < 1024 or unit == "ترابایت":
            text = f"{int(n)}" if unit == "بایت" else f"{n:.1f}".rstrip("0").rstrip(".")
            return to_persian_digits(f"{text} {unit}".replace(".", "٫"))
        n /= 1024


@register.filter
def duration(seconds):
    """مدت: ۳ روز و ۴ ساعت."""
    if seconds in (None, ""):
        return "—"
    s = int(seconds)
    d, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    m = s // 60
    parts = []
    if d:
        parts.append(f"{d} روز")
    if h:
        parts.append(f"{h} ساعت")
    if not d and (m or not parts):
        parts.append(f"{m} دقیقه")
    return to_persian_digits(" و ".join(parts[:2]))


@register.filter
def mod_icon(key):
    return ICONS.get(key, "doc")


@register.filter
def level(percent):
    """رنگ هشدار برای درصد مصرف."""
    try:
        p = float(percent)
    except (TypeError, ValueError):
        return "ok"
    return "bad" if p >= 90 else "warn" if p >= 75 else "ok"


@register.filter
def abs_val(value):
    try:
        return abs(int(value))
    except (TypeError, ValueError):
        return value


@register.filter
def get_item(mapping, key):
    try:
        return mapping.get(key, 0)
    except AttributeError:
        return 0


def _names(arg):
    return {n.strip() for n in str(arg or "").split(",") if n.strip()}


@register.filter
def basic_fields(form, advanced):
    """فیلدهای اصلیِ یک ردیف فرم‌ست (همه به‌جز «پیشرفته‌ها»)؛ فیلدهای پنهان جدا رندر می‌شوند."""
    adv = _names(advanced)
    return [f for f in form.visible_fields() if f.name not in adv]


@register.filter
def advanced_fields(form, advanced):
    adv = _names(advanced)
    return [f for f in form.visible_fields() if f.name in adv]


@register.filter
def has_errors_in(fields):
    return any(f.errors for f in fields)


@register.filter
def field_error_count(form):
    return len(form.errors) if form is not None else 0
