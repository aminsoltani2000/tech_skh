"""محدودسازی نرخ درخواست (Rate Limiting) مبتنی بر Cache جنگو. در تولید باید Cache مشترک (Redis) باشد."""
from functools import wraps

from django.conf import settings
from django.core.cache import cache
from django.shortcuts import render


def client_ip(request):
    """
    آی‌پی کلاینت. به‌طور پیش‌فرض فقط REMOTE_ADDR (جلوگیری از جعل X-Forwarded-For).
    پشت N پراکسی مورد اعتماد (nginx): NUM_PROXIES=N → N-امین مقدار از انتهای هدر.
    """
    n = settings.NUM_PROXIES
    xff = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if n and xff:
        parts = [p.strip() for p in xff.split(",") if p.strip()]
        if len(parts) >= n:
            return parts[-n]
    return request.META.get("REMOTE_ADDR", "") or "unknown"


def hit(scope, ident, limit, window):
    """یک بار مصرف می‌کند؛ True اگر هنوز مجاز است."""
    key = f"rl:{scope}:{ident}"
    cache.add(key, 0, window)
    try:
        count = cache.incr(key)
    except ValueError:  # کلید بین add و incr منقضی شد
        cache.set(key, 1, window)
        count = 1
    return count <= limit


def ratelimit(scope, limit, window, methods=("POST",)):
    """دکوراتور View: بیش از `limit` درخواست در `window` ثانیه از یک آی‌پی → ۴۲۹."""

    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            if request.method in methods and not hit(scope, client_ip(request), limit, window):
                response = render(request, "429.html", status=429)
                response["Retry-After"] = str(window)
                return response
            return view(request, *args, **kwargs)

        return wrapper

    return decorator


def peek(scope, ident):
    """تعداد مصرف‌شدهٔ همین کلید در پنجرهٔ جاری، بدون مصرف‌کردن."""
    return cache.get(f"rl:{scope}:{ident}", 0)
