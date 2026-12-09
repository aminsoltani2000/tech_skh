"""
کش صفحات عمومی فقط برای کاربران ناشناس + ابطال خودکار هنگام تغییر محتوا.

* هر صفحهٔ کش‌شده با «نسخهٔ عمومی کش» کلید می‌خورد؛ هر تغییر در مدل‌های محتوایی نسخه را عوض می‌کند
  (Cache Invalidation) و همهٔ صفحات قدیمی خودبه‌خود بی‌اثر می‌شوند.
* کاربر واردشده هرگز از کش مشترک سرو نمی‌شود (محتوای وابسته به نقش/دسترسی).
* پاسخی که کوکی تنظیم می‌کند (CSRF/session) کش نمی‌شود.
"""
import hashlib
import uuid
from functools import wraps

from django.core.cache import cache
from django.db import transaction

VERSION_KEY = "public_cache_version"


def get_version():
    v = cache.get(VERSION_KEY)
    if v is None:
        v = uuid.uuid4().hex[:8]
        cache.add(VERSION_KEY, v, None)
        v = cache.get(VERSION_KEY) or v
    return v


def bump_version(**kwargs):
    transaction.on_commit(lambda: cache.set(VERSION_KEY, uuid.uuid4().hex[:8], None))


def public_cache(timeout):
    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            if request.method != "GET" or request.user.is_authenticated:
                return view(request, *args, **kwargs)
            digest = hashlib.md5(request.get_full_path().encode()).hexdigest()
            key = f"pc:{get_version()}:{digest}"
            response = cache.get(key)
            if response is None:
                response = view(request, *args, **kwargs)
                if hasattr(response, "render") and callable(response.render):
                    response.render()
                if response.status_code == 200 and not response.cookies:
                    cache.set(key, response, timeout)
            return response

        return wrapper

    return decorator
