"""
بافر شمارندهٔ ترافیک در Redis.

مشکل: میدلور آمار برای هر بازدید ناشناس (حتی وقتی صفحه از کش می‌آید) چند نوشتن در دیتابیس انجام می‌داد؛
این هم فایدهٔ کش را می‌برد هم دیتابیس را گلوگاه می‌کرد.

اینجا: هر بازدید فقط یک round-trip به Redis (HINCRBY/SADD در یک pipeline) و دقیقه‌ای `manage.py flush_traffic`
مجموع را با چند UPDATE به دیتابیس می‌برد.

کلیدها (همه با پیشوند tb:؛ کلیدهای کش جنگو پیشوند «:1:» دارند و تداخل ندارند):
  tb:<روز>:h   hash — فیلد "__views__" = کل بازدید روز؛ فیلد "p:<path>" = بازدید همان نشانی
  tb:<روز>:v   set  — شناسهٔ ناشناس بازدیدکننده‌های یکتای روز
  tb:dates     set  — روزهایی که چیزی در بافر دارند
  tb:flush-lock    — قفل کوتاه‌مدت تا دو flush هم‌زمان یک عدد را دوبار نشمارند

سازگاری: داده‌هایی که در Redis می‌مانند فقط شمارندهٔ آماری‌اند؛ اگر Redis خالی شود حداکثر آمار چند دقیقه از دست می‌رود،
نه محتوا یا حساب کاربری.
"""
import logging
from datetime import date, timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import F
from django.db.models.functions import Greatest
from django.utils import timezone

from .models import DailyTraffic, PageHitDaily

logger = logging.getLogger(__name__)

TTL = 4 * 24 * 3600          # کلیدهای هر روز بعد از ۴ روز خودکار پاک می‌شوند (شبکهٔ اطمینان)
VIEWS_FIELD = "__views__"
VFLUSHED_FIELD = "__vflushed__"   # اندازهٔ مجموعهٔ یکتاها در آخرین flush؛ تا بدون بازدید تازه، هر دقیقه دیتابیس نخورد
DATES_KEY = "tb:dates"
LOCK_KEY = "tb:flush-lock"
LOCK_TTL = 120

_client = None


def enabled():
    return bool(getattr(settings, "TRAFFIC_BUFFER", False) and getattr(settings, "REDIS_URL", ""))


def get_client():
    """اتصال Redis (تنبل). timeout کوتاه تا قطعی Redis صفحه را معطل نکند. در تست‌ها با mock جایگزین می‌شود."""
    global _client
    if _client is None:
        import redis

        _client = redis.Redis.from_url(
            settings.REDIS_URL, decode_responses=True, socket_timeout=1, socket_connect_timeout=1
        )
    return _client


def _hkey(day):
    return f"tb:{day.isoformat()}:h"


def _vkey(day):
    return f"tb:{day.isoformat()}:v"


def record(day, path, visitor):
    """یک بازدید را در بافر می‌شمارد (یک round-trip)."""
    r = get_client()
    pipe = r.pipeline(transaction=False)
    pipe.hincrby(_hkey(day), VIEWS_FIELD, 1)
    pipe.hincrby(_hkey(day), "p:" + path[:200], 1)
    pipe.sadd(_vkey(day), visitor)
    pipe.expire(_hkey(day), TTL)
    pipe.expire(_vkey(day), TTL)
    pipe.sadd(DATES_KEY, day.isoformat())
    pipe.execute()


def _bump_by(model, lookup, field, n):
    """n واحد اضافه می‌کند؛ اگر ردیف نبود می‌سازد (مثل middleware._bump ولی با مقدار دلخواه)."""
    if model.objects.filter(**lookup).update(**{field: F(field) + n}):
        return
    _, created = model.objects.get_or_create(**lookup, defaults={field: n})
    if not created:
        model.objects.filter(**lookup).update(**{field: F(field) + n})


def _flush_day(r, day):
    """بافر یک روز را به دیتابیس می‌برد. → (views, تعداد نشانی). پس از موفقیت دقیقاً همان مقدار را از بافر کم می‌کند."""
    hkey = _hkey(day)
    snap = r.hgetall(hkey)
    views = max(int(snap.get(VIEWS_FIELD, 0)), 0)
    paths = {}
    for field, value in snap.items():
        if field.startswith("p:") and int(value) > 0:
            paths[field[2:][:200]] = int(value)
    visitors = r.scard(_vkey(day))
    if not views and not paths and visitors <= int(snap.get(VFLUSHED_FIELD, 0)):
        return 0, 0

    with transaction.atomic():
        DailyTraffic.objects.get_or_create(date=day)
        # یکتا = بیشینهٔ ثبت‌شده و اندازهٔ فعلی مجموعه (مجموعه در طول روز فقط بزرگ می‌شود؛ flush تکراری چیزی اضافه نمی‌کند)
        DailyTraffic.objects.filter(date=day).update(views=F("views") + views, visitors=Greatest(F("visitors"), visitors))
        for path, n in paths.items():
            _bump_by(PageHitDaily, {"date": day, "path": path}, "count", n)

    # فقط بعد از commit موفق؛ بازدیدهایی که حین flush رسیده‌اند در بافر می‌مانند.
    pipe = r.pipeline(transaction=False)
    pipe.hset(hkey, VFLUSHED_FIELD, visitors)
    if views:
        pipe.hincrby(hkey, VIEWS_FIELD, -views)
    for path, n in paths.items():
        pipe.hincrby(hkey, "p:" + path, -n)
    pipe.execute()
    return views, len(paths)


def flush(today=None):
    """
    همهٔ روزهای بافر را به دیتابیس می‌برد. → dict خلاصه، یا None اگر flush دیگری در جریان است.
    روزهای قدیمی‌تر از دیروز بعد از flush کاملاً از Redis پاک می‌شوند.
    """
    today = today or timezone.localdate()
    r = get_client()
    if not r.set(LOCK_KEY, "1", nx=True, ex=LOCK_TTL):
        return None
    summary = {"days": 0, "views": 0, "paths": 0}
    try:
        for raw in sorted(r.smembers(DATES_KEY)):
            try:
                day = date.fromisoformat(raw)
            except ValueError:
                r.srem(DATES_KEY, raw)
                continue
            views, npaths = _flush_day(r, day)
            summary["views"] += views
            summary["paths"] += npaths
            summary["days"] += 1 if (views or npaths) else 0
            if day < today - timedelta(days=1):
                r.delete(_hkey(day), _vkey(day))
                r.srem(DATES_KEY, raw)
    finally:
        r.delete(LOCK_KEY)
    return summary
