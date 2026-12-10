"""
شمارندهٔ ترافیک سایت. فقط صفحه‌های HTML موفق (۲۰۰) که انسان دیده است؛ بدون ربات، داشبورد، فایل و پنل مدیریت.
هرگز نباید صفحه را خراب کند: هر خطا لاگ می‌شود و نادیده گرفته می‌شود.
"""
import hashlib
import logging
import re

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from apps.core.ratelimit import client_ip

from . import traffic_buffer
from .models import DailyTraffic, DailyVisitor, PageHitDaily

logger = logging.getLogger(__name__)

BOT_RE = re.compile(
    r"bot|crawl|spider|slurp|preview|monitor|uptime|pingdom|lighthouse|headless|curl|wget|python-requests|httpx|"
    r"axios|go-http|facebookexternalhit|embedly|whatsapp|telegram",
    re.I,
)
SKIP_PREFIXES = ("/dashboard/", "/accounts/", "/files/", "/sitemap", "/robots.txt", "/favicon", "/search/")


def _skip_path(path):
    prefixes = SKIP_PREFIXES + (
        "/" + str(getattr(settings, "STATIC_URL", "static/")).strip("/") + "/",
        "/" + str(getattr(settings, "MEDIA_URL", "media/")).strip("/") + "/",
        "/" + str(getattr(settings, "ADMIN_URL", "admin/")).lstrip("/"),
    )
    return path.startswith(prefixes)


def _bump(model, lookup, field="views", default=1):
    """یک واحد اضافه می‌کند؛ اگر ردیف نبود می‌سازد (بدون شرایط رقابتی)."""
    if model.objects.filter(**lookup).update(**{field: F(field) + 1}):
        return
    _, created = model.objects.get_or_create(**lookup, defaults={field: default})
    if not created:
        model.objects.filter(**lookup).update(**{field: F(field) + 1})


class TrafficMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        try:
            self.track(request, response)
        except Exception:  # noqa: BLE001 — شمارنده نباید صفحه را خراب کند
            logger.exception("traffic tracking failed")
        return response

    def track(self, request, response):
        if not getattr(settings, "TRAFFIC_TRACKING", True):
            return
        if request.method != "GET" or response.status_code != 200 or getattr(response, "streaming", False):
            return
        if not response.get("Content-Type", "").startswith("text/html"):
            return
        path = request.path
        if _skip_path(path):
            return
        ua = request.META.get("HTTP_USER_AGENT", "")
        if not ua or BOT_RE.search(ua):
            return
        if request.META.get("HTTP_PURPOSE") == "prefetch" or request.META.get("HTTP_SEC_PURPOSE", "").startswith("prefetch"):
            return
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated and getattr(user, "has_dashboard_access", False):
            return  # مدیران و نویسندگان در آمار نمی‌آیند

        today = timezone.localdate()
        ip = client_ip(request)
        visitor = hashlib.sha256(f"{settings.SECRET_KEY}|{today}|{ip}|{ua}".encode()).hexdigest()[:32]
        if traffic_buffer.enabled():
            # مسیر سریع: فقط یک round-trip به Redis؛ انتقال به دیتابیس با `manage.py flush_traffic` (cron)
            traffic_buffer.record(today, path[:200], visitor)
            return
        with transaction.atomic():
            _bump(DailyTraffic, {"date": today})
            _bump(PageHitDaily, {"date": today, "path": path[:200]}, field="count")
            if cache.add(f"tv:{today}:{visitor}", 1, 90000):  # فقط بار اول هر بازدیدکننده در روز به DB می‌رود
                _, created = DailyVisitor.objects.get_or_create(date=today, visitor=visitor)
                if created:
                    DailyTraffic.objects.filter(date=today).update(visitors=F("visitors") + 1)
        self.maybe_prune(today)

    @staticmethod
    def maybe_prune(today):
        """روزی یک‌بار: شناسه‌های بازدیدکنندهٔ قدیمی و آمار صفحه‌های خیلی قدیمی را پاک می‌کند."""
        if cache.add(f"traffic-prune:{today}", 1, 90000):
            prune_traffic(today)


def prune_traffic(today=None, keep_days=None):
    today = today or timezone.localdate()
    keep_days = keep_days or getattr(settings, "TRAFFIC_RETENTION_DAYS", 400)
    from datetime import timedelta

    DailyVisitor.objects.filter(date__lt=today - timedelta(days=2)).delete()
    PageHitDaily.objects.filter(date__lt=today - timedelta(days=keep_days)).delete()
