from django import template
from django.core.cache import cache

from apps.core.cache import get_version
from apps.core.embeds import video_embed_url
from apps.core.jalali import format_jalali, to_persian_digits

register = template.Library()


@register.filter
def jdate(value):
    """۱۳ آذر ۱۴۰۵"""
    return format_jalali(value)


@register.filter
def jdatetime(value):
    """۱۳ آذر ۱۴۰۵، ۱۴:۳۰"""
    return format_jalali(value, with_time=True)


def _local(value):
    from django.utils import timezone
    import datetime
    if isinstance(value, datetime.datetime) and timezone.is_aware(value):
        return timezone.localtime(value)
    return value


@register.filter
def jday(value):
    """روز ماه شمسی: ۱۳"""
    from apps.core.jalali import gregorian_to_jalali
    if not value:
        return ""
    v = _local(value)
    return to_persian_digits(gregorian_to_jalali(v.year, v.month, v.day)[2])


@register.filter
def jmonth(value):
    """نام ماه شمسی: آذر"""
    from apps.core.jalali import MONTHS, gregorian_to_jalali
    if not value:
        return ""
    v = _local(value)
    return MONTHS[gregorian_to_jalali(v.year, v.month, v.day)[1] - 1]


@register.filter
def jtime(value):
    """ساعت محلی: ۱۴:۳۰"""
    if not value:
        return ""
    return to_persian_digits(f"{_local(value):%H:%M}")


@register.simple_tag
def jtoday():
    """امروز به شمسی: شنبه ۱۴ آذر ۱۴۰۵ (فقط نام روز، بدون تقویم رسمی)"""
    from django.utils import timezone
    now = timezone.localtime()
    names = ["دوشنبه", "سه‌شنبه", "چهارشنبه", "پنجشنبه", "جمعه", "شنبه", "یکشنبه"]
    return f"{names[now.weekday()]} {format_jalali(now.date())}"


@register.filter
def fa_digits(value):
    return to_persian_digits(value)


def _user_levels(user):
    from apps.core.models import Visibility

    levels = {Visibility.PUBLIC}
    if user.is_authenticated:
        levels.add(Visibility.MEMBERS)
        if getattr(user, "has_panel_access", False):
            levels.add(Visibility.PRIVATE)
    return levels


@register.inclusion_tag("core/_menu.html", takes_context=True)
def menu(context, key):
    """{% menu "main" %} — ساختار منو با یک Query (کش‌شده تا تغییر محتوا)."""
    user = context["request"].user
    cache_key = f"menu:{get_version()}:{key}"
    tree = cache.get(cache_key)
    if tree is None:
        from apps.core.models import MenuItem

        qs = MenuItem.objects.filter(menu__key=key, is_active=True).order_by("order", "id")
        by_parent = {}
        for it in qs:
            by_parent.setdefault(it.parent_id, []).append(it)
        tree = [
            {"item": it, "children": by_parent.get(it.id, [])} for it in by_parent.get(None, [])
        ]
        cache.set(cache_key, tree, 300)
    levels = _user_levels(user)
    request = context["request"]
    path, full = request.path, request.get_full_path()

    def active(url):
        base = url.split("?", 1)[0]
        return path == "/" if base == "/" else path.startswith(base)

    visible = []
    for n in tree:
        if n["item"].visibility not in levels:
            continue
        kids = [{"item": c, "active": c.url == full} for c in n["children"] if c.visibility in levels]
        visible.append({"item": n["item"], "children": kids,
                        "active": active(n["item"].url) or any(k["active"] for k in kids)})
    return {"nodes": visible}


@register.filter
def embed_url(value):
    """نشانی iframe برای لینک آپارات/یوتیوب/ویمئو؛ ناشناخته = رشتهٔ خالی (قالب به لینک ساده برمی‌گردد)."""
    return video_embed_url(value) or ""


@register.filter
def media_items(attachments):
    """فیلم و صوت‌ها (برای پخش درون صفحه)."""
    return [a for a in (attachments or []) if a.kind in ("video", "audio")]


@register.filter
def file_items(attachments):
    """بقیهٔ پیوست‌ها (فایل، تصویر، لینک) که به‌صورت فهرست دریافت نمایش داده می‌شوند."""
    return [a for a in (attachments or []) if a.kind not in ("video", "audio")]
