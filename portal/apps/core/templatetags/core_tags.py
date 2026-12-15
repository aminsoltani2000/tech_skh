import json
from functools import lru_cache

from django import template
from django.conf import settings
from django.contrib.staticfiles import finders
from django.core.cache import cache
from django.templatetags.static import static
from django.utils.safestring import mark_safe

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

    def section(url):
        """بخش یک نشانی (بدون query)؛ برای «#» و نشانی بیرونی خالی است."""
        base = url.split("?", 1)[0]
        return base if base.startswith("/") and base != "/" else ""

    visible = []
    for n in tree:
        if n["item"].visibility not in levels:
            continue
        parent_section = section(n["item"].url)
        kids = []
        for c in n["children"]:
            if c.visibility not in levels:
                continue
            # زیرمنو با بخش مستقل (مثل وبینارها زیر آموزش معلمان) در همهٔ صفحه‌های آن بخش فعال است؛
            # زیرمنوهای هم‌بخش با والد (مقاطع) فقط با نشانی دقیق.
            own = section(c.url)
            kids.append({"item": c, "active": c.url == full or (bool(own) and own != parent_section and path.startswith(own))})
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


@register.filter
def ld_json(data):
    """داده‌ساختاریافتهٔ JSON-LD → <script type="application/ld+json"> امن (جلوگیری از بسته‌شدن زودهنگام تگ)."""
    if not data:
        return ""
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    raw = raw.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    return mark_safe(f'<script type="application/ld+json">{raw}</script>')


@lru_cache(maxsize=4)
def _static_exists(path):
    try:
        return bool(finders.find(path))
    except Exception:  # noqa: BLE001 — نبودن فایل نباید صفحه را خراب کند
        return False


@register.simple_tag(takes_context=True)
def default_og_image(context):
    """نشانی مطلق تصویر پیش‌فرض اشتراک‌گذاری (assets.og_image)؛ فقط اگر فایلش واقعاً وجود داشته باشد، وگرنه رشتهٔ خالی."""
    path = settings.SITE_CONFIG["assets"].get("og_image", "")
    request = context.get("request")
    if not path or request is None or not _static_exists(path):
        return ""
    return request.build_absolute_uri(static(path))


@register.simple_tag
def cover_srcset(fieldfile, sizes="(max-width: 640px) 100vw, (max-width: 1100px) 50vw, 800px"):
    """
    ویژگی‌های srcset و sizes برای تصویر شاخص؛ اگر نسخه‌های کوچک (WebP) ساخته شده باشند.
    `src` همان تصویر اصلی می‌ماند (جایگزین اطمینان‌بخش)؛ اگر نسخه‌ای نبود، خروجی خالی است و صفحه مثل قبل کار می‌کند.
    """
    from django.utils.html import escape

    from apps.core.images import VARIANT_WIDTHS, has_variants, variant_name

    name = getattr(fieldfile, "name", "") or ""
    if not name or not has_variants(fieldfile.storage, name):
        return ""
    srcset = ", ".join(f"{fieldfile.storage.url(variant_name(name, w))} {w}w" for w in VARIANT_WIDTHS)
    return mark_safe(f'srcset="{escape(srcset)}" sizes="{escape(sizes)}"')
