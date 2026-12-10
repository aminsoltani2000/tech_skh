"""
بررسی‌های راه‌اندازی تولید (مستقل از فایل تنظیمات؛ به‌صورت تابع، تا مستقیم قابل‌تست باشد).

چرا؟ گونیکورن چند worker دارد و هر worker پروسهٔ جدا است. کش حافظه‌ای (LocMem) بین آن‌ها مشترک نیست، پس:
  * rate limit چند برابر می‌شود؛
  * فاصلهٔ «ارسال مجدد پیامک» دور زده می‌شود (هزینهٔ پیامک اضافه)؛
  * ابطال کش صفحات فقط در یک worker اثر می‌کند و بقیه محتوای قدیمی نشان می‌دهند.
SQLite هم زیر بار نوشتن هم‌زمان (آمار ترافیک، شمارندهٔ بازدید) خطای «database is locked» می‌دهد.
اگر عمداً یک worker و ترافیک بسیار کم دارید، با ALLOW_LOCAL_CACHE=True / ALLOW_SQLITE=True می‌توان رد کرد.
"""
from django.core.exceptions import ImproperlyConfigured


def validate_production(*, redis_url, db_engine, allow_local_cache=False, allow_sqlite=False):
    """هر پیکربندی ناامن/ناپایدار → ImproperlyConfigured با پیام فارسی و راه‌حل."""
    if not (redis_url or "").strip() and not allow_local_cache:
        raise ImproperlyConfigured(
            "REDIS_URL در محیط تولید الزامی است (مثلاً redis://127.0.0.1:6379/1). بدون آن، هر worker کش جداگانه دارد "
            "و rate limit، فاصلهٔ ارسال مجدد پیامک و ابطال کش صفحات درست کار نمی‌کند. "
            "فقط اگر عمداً با یک worker کار می‌کنید: ALLOW_LOCAL_CACHE=True."
        )
    if "sqlite" in (db_engine or "").lower() and not allow_sqlite:
        raise ImproperlyConfigured(
            "در محیط تولید PostgreSQL لازم است (DATABASE_URL=postgres://...). SQLite زیر بار نوشتن هم‌زمان قفل می‌شود. "
            "فقط برای سایت بسیار کم‌بازدید: ALLOW_SQLITE=True."
        )
