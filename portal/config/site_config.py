"""
پیکربندی هویت سایت (Site Identity)
==================================
همهٔ مشخصات اصلی سایت (نام، عنوان سربرگ، پابرگ، اطلاعات تماس، شبکه‌های اجتماعی، سئو و ...)
فقط از همین فایل خوانده می‌شود و در قالب‌ها با متغیر `SITE` در دسترس است:

    {{ SITE.identity.name }}      {{ SITE.header.title }}      {{ SITE.contact.phones.0 }}

* این فایل «فقط‌خواندنی» بارگذاری می‌شود (MappingProxyType)؛ هیچ کد زمان‌اجرایی نمی‌تواند آن را تغییر دهد.
* برای تغییر مقدار، همین فایل را ویرایش و سرویس را راه‌اندازی مجدد کنید.
* مقدارهای داخل [] نمونه‌اند و باید با اطلاعات واقعی اداره جایگزین شوند.
* اسرار (کلیدها، رمزها) هرگز اینجا نوشته نمی‌شوند؛ آن‌ها در .env هستند.
"""
from types import MappingProxyType

_SITE = {
    # ── هویت کلی ────────────────────────────────────────────
    "identity": {
        "name": "پورتال اداره فناوری و گروه‌های آموزشی خراسان جنوبی",
        "short_name": "فناوری آموزش خراسان جنوبی",
        "tagline": "اطلاع‌رسانی، آموزش و ارتباط معلمان و گروه‌های آموزشی استان",
        "description": "پورتال رسمی اداره فناوری و گروه‌های آموزشی آموزش‌وپرورش خراسان جنوبی",
        "province": "خراسان جنوبی",
        "organization_name": "اداره کل آموزش‌وپرورش خراسان جنوبی",
        "site_url": "https://[your-domain].ir",
        "language_code": "fa",
        "direction": "rtl",
    },
    # ── سربرگ ───────────────────────────────────────────────
    "header": {
        "title": "اداره فناوری آموزشی خراسان جنوبی",
        "subtitle": "پورتال اداره و گروه‌های آموزشی",
        "show_search": True,
    },
    # ── پابرگ ───────────────────────────────────────────────
    "footer": {
        "about_text": "این پورتال با هدف اطلاع‌رسانی و ارائهٔ محتوای آموزشی به معلمان و دانش‌آموزان استان راه‌اندازی شده است.",
        "copyright_text": "تمامی حقوق این پورتال متعلق به اداره فناوری آموزش‌وپرورش خراسان جنوبی است.",
    },
    # ── تماس ────────────────────────────────────────────────
    "contact": {
        "address": "بیرجند، خیابان [نام خیابان]، اداره کل آموزش‌وپرورش خراسان جنوبی",
        "postal_code": "",
        "phones": ("056-00000000",),   # نمونه؛ با شمارهٔ واقعی جایگزین شود
        "emails": ("info@example.ir",),   # نمونه
        "working_hours": "شنبه تا چهارشنبه، ۷:۳۰ تا ۱۴:۳۰",
        "map_url": "",
    },
    # ── شبکه‌های اجتماعی و پیام‌رسان‌ها ─────────────────────
    "social": (
        {"key": "shad", "title": "شاد", "url": ""},
        {"key": "eitaa", "title": "ایتا", "url": ""},
        {"key": "bale", "title": "بله", "url": ""},
        {"key": "telegram", "title": "تلگرام", "url": ""},
        {"key": "instagram", "title": "اینستاگرام", "url": ""},
        {"key": "aparat", "title": "آپارات", "url": ""},
    ),
    # ── سئو و شبکه‌های اجتماعی (Open Graph) ─────────────────
    "seo": {
        "title_suffix": " | فناوری آموزش خراسان جنوبی",
        "default_description": "پورتال رسمی اداره فناوری و گروه‌های آموزشی آموزش‌وپرورش خراسان جنوبی",
        "default_keywords": ("آموزش‌وپرورش", "خراسان جنوبی", "گروه‌های آموزشی", "وبینار", "بانک سؤال"),
        "robots": "index, follow",
    },
    # ── فایل‌های ظاهری (نسبت به STATIC_URL) ────────────────
    "assets": {
        "logo": "img/logo.svg",
        "favicon": "img/favicon.svg",
        "default_cover": "img/default-cover.webp",
        "og_image": "img/og-image.jpg",
    },
    # ── رنگ‌های برند (به‌صورت CSS Variable در همهٔ صفحات اعمال می‌شود) ──
    "theme": {
        "primary": "#1479a0",
        "primary_dark": "#0f6685",
        "accent": "#e9a23b",
        "theme_color": "#1479a0",   # رنگ نوار مرورگر موبایل
    },
    # ── کلیدهای روشن/خاموش‌کردن قابلیت‌ها (Feature Flags) ───
    "features": {
        "user_registration": False,  # بیننده‌ها حساب ندارند؛ همکاران را مدیر می‌سازد
        "search": True,
        "view_counter": True,
        "contact_form": True,
        "webinar_registration_links": True,
    },
    # ── تعداد آیتم در هر صفحه ───────────────────────────────
    "pagination": {
        "default": 12,
        "news": 12,
        "webinars": 12,
        "teacher_resources": 12,
        "educational_content": 12,
        "question_bank": 25,
        "festivals": 12,
        "groups": 15,
        "organizations": 9,
        "reports": 12,
        "search": 10,
        "dashboard": 25,
    },
    # ── تعداد آیتم‌های بخش‌های صفحهٔ اصلی ──────────────────
    "home": {
        "featured_news": 4,
        "latest_news": 9,
        "upcoming_webinars": 6,
        "latest_resources": 6,
    },
}

# کلیدهایی که نبودشان باعث خطای زمان راه‌اندازی می‌شود (جلوگیری از خطای خاموش در قالب‌ها)
_REQUIRED = {
    "identity": ("name", "short_name", "language_code", "direction"),
    "header": ("title",),
    "footer": ("copyright_text",),
    "contact": (),
    "seo": ("title_suffix",),
    "assets": ("logo", "favicon"),
    "theme": ("primary", "primary_dark", "accent"),
    "features": (),
    "pagination": ("default",),
}


def _freeze(value):
    """تبدیل بازگشتی dict → MappingProxyType و list → tuple (غیرقابل تغییر)."""
    if isinstance(value, dict):
        return MappingProxyType({k: _freeze(v) for k, v in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(_freeze(v) for v in value)
    return value


def validate_site_config(site=None):
    from django.core.exceptions import ImproperlyConfigured

    site = site or SITE
    for section, keys in _REQUIRED.items():
        if section not in site:
            raise ImproperlyConfigured(f"site_config: بخش «{section}» تعریف نشده است.")
        for key in keys:
            if not site[section].get(key):
                raise ImproperlyConfigured(f"site_config: کلید «{section}.{key}» الزامی است.")
    if site["identity"]["direction"] not in ("rtl", "ltr"):
        raise ImproperlyConfigured("site_config: identity.direction باید rtl یا ltr باشد.")


SITE = _freeze(_SITE)
