"""تنظیمات تولید: سخت‌گیرانه؛ هر پیکربندی ناامن باعث توقف راه‌اندازی می‌شود."""
from django.core.exceptions import ImproperlyConfigured

from config.prod_checks import validate_production

from .base import *  # noqa: F401,F403
from .base import ALLOWED_HOSTS, DATABASES, REDIS_URL, SECRET_KEY, env

DEBUG = False

if len(SECRET_KEY) < 50 or SECRET_KEY.startswith(("django-insecure", "change-me")):
    raise ImproperlyConfigured("SECRET_KEY در محیط تولید باید تصادفی و حداقل ۵۰ کاراکتر باشد.")
if not ALLOWED_HOSTS:
    raise ImproperlyConfigured("ALLOWED_HOSTS در محیط تولید باید تنظیم شود.")

validate_production(
    redis_url=REDIS_URL,
    db_engine=DATABASES["default"]["ENGINE"],
    allow_local_cache=env.bool("ALLOW_LOCAL_CACHE", default=False),
    allow_sqlite=env.bool("ALLOW_SQLITE", default=False),
)

SECURE_SSL_REDIRECT = env.bool("SECURE_SSL_REDIRECT", default=True)
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")  # پشت nginx
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = env.int("SECURE_HSTS_SECONDS", default=31536000)
SECURE_HSTS_INCLUDE_SUBDOMAINS = env.bool("SECURE_HSTS_INCLUDE_SUBDOMAINS", default=False)
SECURE_HSTS_PRELOAD = False
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
