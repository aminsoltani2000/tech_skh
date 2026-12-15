"""
کش صفحات عمومی فقط برای کاربران ناشناس + ابطال خودکار هنگام تغییر محتوا.

* هر صفحهٔ کش‌شده با «نسخهٔ عمومی کش» کلید می‌خورد؛ هر تغییر در مدل‌های محتوایی نسخه را عوض می‌کند
  (Cache Invalidation) و همهٔ صفحات قدیمی خودبه‌خود بی‌اثر می‌شوند.
* کاربر واردشده هرگز از کش مشترک سرو نمی‌شود (محتوای وابسته به نقش/دسترسی).
* پاسخی که کوکی تنظیم می‌کند (CSRF/session) کش نمی‌شود.
* در کلید فقط پارامترهایی می‌آیند که صفحه واقعاً می‌خواند (page، sort، q و فیلدهای فرم‌های فیلتر). پارامتر ناشناس
  (مثل ‏`?junk=N` یا ‏`utm_*`) نه کلید تازه می‌سازد و نه چیزی در کش می‌نویسد؛ اگر نسخهٔ تمیزِ همان صفحه در کش باشد
  همان داده می‌شود، وگرنه یک‌بار رندر می‌شود و ذخیره نمی‌شود (پس کش با آدرس‌های ساختگی پر نمی‌شود).
"""
import hashlib
import uuid
from functools import wraps
from urllib.parse import parse_qsl, urlencode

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


_BASE_PARAMS = frozenset({"page", "sort", "q"})
_allowed_cache = (-1, _BASE_PARAMS)


def allowed_query_params():
    """نام پارامترهای GET که صفحه‌های کش‌شده می‌خوانند: page/sort/q + فیلدهای همهٔ فرم‌های فیلتر عمومی."""
    global _allowed_cache
    from apps.core.forms import PublicFilterForm

    def walk(cls):
        for sub in cls.__subclasses__():
            yield sub
            yield from walk(sub)

    subs = list(walk(PublicFilterForm))
    if _allowed_cache[0] != len(subs):
        names = set(_BASE_PARAMS) | set(PublicFilterForm.base_fields)
        for sub in subs:
            names.update(sub.base_fields)
        _allowed_cache = (len(subs), frozenset(names))
    return _allowed_cache[1]


def cache_path_key(request, params=None):
    """(مسیر + فقط پارامترهای مجاز به همان ترتیب، آیا درخواست «تمیز» است؟)

    params=None: پارامترهای فرم‌های فیلتر (لیست‌ها)؛ params=(): صفحه‌ای که هیچ پارامتری نمی‌خواند (صفحهٔ اصلی، صفحه‌های ثابت).
    """
    pairs = parse_qsl(request.META.get("QUERY_STRING", ""), keep_blank_values=True)
    allowed = allowed_query_params() if params is None else frozenset(params)
    known = [(k, v) for k, v in pairs if k in allowed]
    path = request.path + ("?" + urlencode(known) if known else "")
    return path, len(known) == len(pairs)


def public_cache(timeout, params=None):
    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            if request.method != "GET" or request.user.is_authenticated:
                return view(request, *args, **kwargs)
            path, clean = cache_path_key(request, params)
            digest = hashlib.md5(path.encode()).hexdigest()
            key = f"pc:{get_version()}:{digest}"
            response = cache.get(key)
            if response is None:
                response = view(request, *args, **kwargs)
                if hasattr(response, "render") and callable(response.render):
                    response.render()
                if clean and response.status_code == 200 and not response.cookies:
                    cache.set(key, response, timeout)
            return response

        return wrapper

    return decorator
