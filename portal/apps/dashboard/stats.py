"""
محاسبهٔ آمار داشبورد: ترافیک، بازدید محتوا، وضعیت سرور و نمودارهای SVG (بدون هیچ کتابخانهٔ جاوااسکریپت).
همهٔ خروجی‌ها دیکشنری/لیست ساده‌اند تا بتوان کش کرد.
"""
import os
import platform
import shutil
import sys
import time
from datetime import timedelta

import django
from django.conf import settings
from django.contrib.contenttypes.models import ContentType
from django.core.cache import cache
from django.db import connection
from django.db.models import Count, Sum
from django.urls import NoReverseMatch, reverse
from django.utils import timezone

from apps.core import permissions as perms
from apps.core.jalali import MONTHS, gregorian_to_jalali, to_persian_digits
from apps.core.models import PublishStatus, ViewDaily

from .models import DailyTraffic, PageHitDaily
from .registry import REGISTRY

try:  # اختیاری؛ بدون آن هم با روش‌های جایگزین کار می‌کنیم
    import psutil
except ImportError:  # pragma: no cover
    psutil = None

_STARTED = time.time()
if psutil:
    psutil.cpu_percent(None)  # اولین فراخوانی مبنا را می‌سازد؛ بعدی‌ها درصد واقعی می‌دهند


# ───────────────────────── وضعیت سرور ─────────────────────────
def _meminfo_linux():
    try:
        info = {}
        with open("/proc/meminfo", encoding="ascii") as f:
            for line in f:
                k, _, v = line.partition(":")
                info[k] = int(v.split()[0]) * 1024
        total = info["MemTotal"]
        avail = info.get("MemAvailable", info.get("MemFree", 0))
        return total, total - avail
    except (OSError, KeyError, ValueError):
        return None


def _meminfo_windows():
    try:
        import ctypes

        class MEMSTAT(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        st = MEMSTAT()
        st.dwLength = ctypes.sizeof(MEMSTAT)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st))
        return st.ullTotalPhys, st.ullTotalPhys - st.ullAvailPhys
    except Exception:  # noqa: BLE001
        return None


def _ram():
    if psutil:
        vm = psutil.virtual_memory()
        return vm.total, vm.total - vm.available
    return (_meminfo_windows() if os.name == "nt" else _meminfo_linux()) or (None, None)


def _cpu():
    if psutil:
        return psutil.cpu_percent(None), (os.cpu_count() or 1)
    try:
        cores = os.cpu_count() or 1
        return min(100.0, os.getloadavg()[0] / cores * 100), cores
    except (AttributeError, OSError):
        return None, os.cpu_count() or 1


def _process_rss():
    if psutil:
        return psutil.Process().memory_info().rss
    try:
        import resource

        rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return rss * (1 if sys.platform == "darwin" else 1024)
    except Exception:  # noqa: BLE001
        return None


def _boot_uptime():
    if psutil:
        return int(time.time() - psutil.boot_time())
    try:
        with open("/proc/uptime", encoding="ascii") as f:
            return int(float(f.read().split()[0]))
    except (OSError, ValueError):
        return None


def _pct(used, total):
    return round(used / total * 100, 1) if total else None


def live_stats():
    """اعداد سبکِ لحظه‌ای (برای به‌روزرسانی هر چند ثانیه)."""
    cpu, cores = _cpu()
    total, used = _ram()
    try:
        du = shutil.disk_usage(settings.BASE_DIR)
        disk = {"total": du.total, "used": du.used, "percent": _pct(du.used, du.total)}
    except OSError:
        disk = {"total": None, "used": None, "percent": None}
    return {
        "cpu": {"percent": None if cpu is None else round(cpu, 1), "cores": cores},
        "ram": {"total": total, "used": used, "percent": _pct(used, total) if total else None},
        "disk": disk,
        "process_rss": _process_rss(),
        "time": timezone.localtime().strftime("%H:%M:%S"),
    }


def _dir_size(path, limit=200_000):
    size = n = 0
    for root, _dirs, files in os.walk(path):
        for name in files:
            try:
                size += os.path.getsize(os.path.join(root, name))
            except OSError:
                pass
            n += 1
            if n >= limit:
                return size, n
    return size, n


def _db_size():
    try:
        if connection.vendor == "sqlite":
            name = str(connection.settings_dict["NAME"])
            return os.path.getsize(name) if os.path.exists(name) else None
        if connection.vendor == "postgresql":
            with connection.cursor() as c:
                c.execute("SELECT pg_database_size(current_database())")
                return c.fetchone()[0]
    except Exception:  # noqa: BLE001
        return None
    return None


def system_info():
    """اطلاعات کامل‌تر برای صفحهٔ «سلامت سامانه» (کش ۱ دقیقه‌ای برای بخش‌های سنگین)."""
    data = live_stats()

    def heavy():
        media_root = str(settings.MEDIA_ROOT)
        msize, mfiles = _dir_size(media_root) if os.path.isdir(media_root) else (0, 0)
        return {"media_size": msize, "media_files": mfiles, "db_size": _db_size()}

    data.update(cache.get_or_set("dash:sysinfo", heavy, 120))
    cache_backend = settings.CACHES["default"]["BACKEND"].rsplit(".", 1)[-1]
    data.update({
        "python": platform.python_version(),
        "django": django.get_version(),
        "platform": platform.platform(),
        "db_vendor": {"sqlite": "SQLite", "postgresql": "PostgreSQL", "mysql": "MySQL"}.get(connection.vendor, connection.vendor),
        "cache": cache_backend,
        "debug": settings.DEBUG,
        "app_uptime": int(time.time() - _STARTED),
        "boot_uptime": _boot_uptime(),
        "psutil": bool(psutil),
        "warnings": _warnings(),
    })
    return data


def _warnings():
    out = []
    if settings.DEBUG:
        out.append("حالت DEBUG روشن است؛ در سرور واقعی باید خاموش باشد.")
    if not settings.DEBUG and settings.CACHES["default"]["BACKEND"].endswith("LocMemCache"):
        out.append("کش در حافظهٔ هر پردازه است (Redis تنظیم نشده)؛ در چند پردازه، محدودیت نرخ و شمارندهٔ بازدید دقیق نیست.")
    if settings.ADMIN_URL == "admin/" and not settings.DEBUG:
        out.append("نشانی پنل Django Admin هنوز پیش‌فرض است؛ ADMIN_URL را غیرقابل‌حدس کنید.")
    if connection.vendor == "sqlite" and not settings.DEBUG:
        out.append("پایگاه داده SQLite است؛ برای سرور واقعی PostgreSQL پیشنهاد می‌شود.")
    if not psutil:
        out.append("کتابخانهٔ psutil نصب نیست؛ آمار سرور با روش ساده‌تر محاسبه می‌شود (pip install psutil).")
    return out


# ───────────────────────── ترافیک ─────────────────────────
def short_jalali(d):
    _, jm, jd = gregorian_to_jalali(d.year, d.month, d.day)
    return to_persian_digits(f"{jd} {MONTHS[jm - 1]}")


def traffic_series(days):
    """بازدید صفحه، بازدیدکننده یکتا و بازدید محتوا برای `days` روز اخیر (روزهای بدون داده = صفر)."""
    today = timezone.localdate()
    start = today - timedelta(days=days - 1)
    traffic = {r["date"]: r for r in DailyTraffic.objects.filter(date__gte=start).values("date", "views", "visitors")}
    content = dict(
        ViewDaily.objects.filter(date__gte=start).values_list("date").annotate(n=Sum("count")).order_by()
    )
    series = []
    for i in range(days):
        d = start + timedelta(days=i)
        t = traffic.get(d, {})
        series.append({
            "date": d, "label": short_jalali(d), "views": t.get("views", 0), "visitors": t.get("visitors", 0),
            "content_views": content.get(d, 0),
        })
    return series


def traffic_summary(series):
    today = series[-1] if series else {"views": 0, "visitors": 0}
    yesterday = series[-2] if len(series) > 1 else {"views": 0, "visitors": 0}
    total_views = sum(s["views"] for s in series)
    total_visitors = sum(s["visitors"] for s in series)
    peak = max(series, key=lambda s: s["views"]) if series else None

    def delta(a, b):
        if not b:
            return None
        return round((a - b) / b * 100)

    return {
        "today_views": today["views"], "today_visitors": today["visitors"],
        "views_delta": delta(today["views"], yesterday["views"]),
        "visitors_delta": delta(today["visitors"], yesterday["visitors"]),
        "total_views": total_views, "total_visitors": total_visitors,
        "avg_views": round(total_views / len(series)) if series else 0,
        "peak": peak if peak and peak["views"] else None,
        "days": len(series),
    }


def top_pages(days, limit=12):
    start = timezone.localdate() - timedelta(days=days - 1)
    rows = list(
        PageHitDaily.objects.filter(date__gte=start).values("path").annotate(n=Sum("count")).order_by("-n")[:limit]
    )
    top = rows[0]["n"] if rows else 0
    for r in rows:
        r["pct"] = round(r["n"] / top * 100) if top else 0
    return rows


# ───────────────────────── محتوا ─────────────────────────
def _has_field(model, name):
    return any(f.name == name for f in model._meta.get_fields())


def view_modules():
    return [m for m in REGISTRY.values() if _has_field(m.model, "view_count")]


def _public_url(obj):
    try:
        if getattr(obj, "is_live", False) and hasattr(obj, "get_absolute_url"):
            return obj.get_absolute_url()
    except (NoReverseMatch, AttributeError):
        pass
    return ""


def _row(module, obj):
    return {
        "module": module.title, "key": module.key, "pk": obj.pk, "title": str(obj)[:90],
        "status": obj.status, "status_label": obj.get_status_display(),
        "views": getattr(obj, "view_count", None), "updated_at": obj.updated_at,
        "edit_url": reverse(f"dashboard:{module.url_name}_edit", args=[obj.pk]),
        "public_url": _public_url(obj),
    }


def _load_rows(picked):
    """picked: [(module, pk)] ← فقط همین چند شیء از DB خوانده می‌شود (یک Query برای هر ماژول)."""
    by_module = {}
    for module, pk in picked:
        by_module.setdefault(module.key, (module, []))[1].append(pk)
    objs = {}
    for key, (module, pks) in by_module.items():
        for o in module.model._default_manager.filter(pk__in=pks):
            objs[(key, o.pk)] = _row(module, o)
    return [objs[(m.key, pk)] for m, pk in picked if (m.key, pk) in objs]


def recent_items(user, limit=8):
    cands = []
    for m in REGISTRY.values():
        if not perms.can_access_module(user, m):
            continue
        qs = perms.editable_queryset(user, m).order_by("-updated_at").values_list("pk", "updated_at")[:limit]
        cands += [(ts, m, pk) for pk, ts in qs]
    cands.sort(key=lambda c: c[0], reverse=True)
    return _load_rows([(m, pk) for _ts, m, pk in cands[:limit]])


def top_content(user, limit=8):
    """پربازدیدترین محتوای منتشرشده بر اساس شمارندهٔ کل."""
    cands = []
    for m in view_modules():
        if not perms.can_access_module(user, m):
            continue
        qs = (
            perms.editable_queryset(user, m).filter(status=PublishStatus.PUBLISHED, view_count__gt=0)
            .order_by("-view_count").values_list("pk", "view_count")[:limit]
        )
        cands += [(v, m, pk) for pk, v in qs]
    cands.sort(key=lambda c: c[0], reverse=True)
    rows = _load_rows([(m, pk) for _v, m, pk in cands[:limit]])
    top = rows[0]["views"] if rows else 0
    for r in rows:
        r["pct"] = round(r["views"] / top * 100) if top else 0
    return rows


def trending_content(days, limit=8):
    """پربازدیدترین‌ها در بازهٔ اخیر (از شمارندهٔ روزانه)."""
    start = timezone.localdate() - timedelta(days=days - 1)
    rows = list(
        ViewDaily.objects.filter(date__gte=start).values("content_type", "object_id").annotate(n=Sum("count"))
        .order_by("-n")[:limit]
    )
    modules = {m.model: m for m in REGISTRY.values()}
    picked = []
    for r in rows:
        m = modules.get(ContentType.objects.get_for_id(r["content_type"]).model_class())
        if m:
            picked.append((m, r["object_id"], r["n"]))
    loaded = {(row["key"], row["pk"]): row for row in _load_rows([(m, pk) for m, pk, _n in picked])}
    top = picked[0][2] if picked else 0
    out = []
    for m, pk, n in picked:
        row = loaded.get((m.key, pk))
        if row:
            out.append({**row, "period_views": n, "pct": round(n / top * 100) if top else 0})
    return out


def views_by_module():
    """مجموع بازدید هر نوع محتوا + سهم درصدی."""
    rows = []
    for m in view_modules():
        total = m.model._default_manager.filter(deleted_at__isnull=True).aggregate(n=Sum("view_count"))["n"] or 0
        rows.append({"title": m.title, "key": m.key, "views": total})
    rows.sort(key=lambda r: r["views"], reverse=True)
    top = rows[0]["views"] if rows else 0
    for r in rows:
        r["pct"] = round(r["views"] / top * 100) if top else 0
    return [r for r in rows if r["views"]]


def module_cards(user):
    cards = []
    for m in REGISTRY.values():
        if not perms.can_access_module(user, m):
            continue
        counts = dict(
            perms.editable_queryset(user, m).order_by().values_list("status").annotate(n=Count("pk", distinct=True))
        )
        total = sum(counts.values())
        cards.append({
            "module": m, "counts": counts, "total": total, "review": counts.get(PublishStatus.REVIEW, 0),
            "published": counts.get(PublishStatus.PUBLISHED, 0), "draft": counts.get(PublishStatus.DRAFT, 0),
            "pct": round(counts.get(PublishStatus.PUBLISHED, 0) / total * 100) if total else 0,
            "can_create": perms.can_create(user, m),
        })
    return cards


def admin_overview(user):
    """بخش‌های سنگین صفحهٔ اصلی مدیر؛ یک دقیقه کش می‌شود (برای همهٔ مدیران یکسان است)."""
    def build():
        series = traffic_series(14)
        return {
            "series": series, "summary": traffic_summary(series), "top_content": top_content(user, 6),
            "content_views_total": sum(r["views"] for r in views_by_module()),
        }

    return cache.get_or_set("dash:overview", build, 60)


# ───────────────────────── نمودار SVG ─────────────────────────
def _nice_max(v):
    """سقف محور عمودی مضربی از ۴ تا چهار خط راهنمای گرد داشته باشیم."""
    import math

    if v <= 4:
        return 4
    raw = v / 4
    exp = 10 ** int(math.floor(math.log10(raw)))
    for m in (1, 2, 5, 10):
        if raw <= m * exp:
            return int(m * exp) * 4
    return int(10 * exp) * 4


def line_chart(series, keys, width=620, height=260):
    """
    نمودار خطی/ناحیه‌ای SVG. محور زمان راست‌به‌چپ است (قدیمی‌ترین روز در راست).
    keys: [("views", "بازدید صفحه"), ("visitors", "بازدیدکننده")] ← اولین کلید با ناحیهٔ رنگی.
    """
    pl, pr, pt, pb = 10, 46, 14, 32  # راست برای برچسب محور عمودی
    w, h = width - pl - pr, height - pt - pb
    n = len(series)
    peak = max([s[k] for s in series for k, _ in keys] + [1])
    top = _nice_max(peak)
    step = w / (n - 1) if n > 1 else 0

    def x(i):
        return round(width - pr - i * step, 1)

    def y(v):
        return round(pt + h - (v / top) * h, 1)

    out = {"width": width, "height": height, "series": [], "yticks": [], "xlabels": [], "cols": [], "empty": not any(s[k] for s in series for k, _ in keys)}
    for i in range(5):
        v = top * i // 4
        out["yticks"].append({"y": y(v), "label": to_persian_digits(int(v)), "x1": pl, "x2": width - pr, "xt": width - pr + 6})
    every = max(1, round(n / 7))
    for i, s in enumerate(series):
        if i % every == 0 or i == n - 1:
            out["xlabels"].append({"x": x(i), "label": s["label"], "y": height - 9})
    col_w = max(step, 8)
    for i, s in enumerate(series):
        tip = " — ".join([s["label"]] + [f"{lbl}: {to_persian_digits(s[k])}" for k, lbl in keys])
        out["cols"].append({"x": round(x(i) - col_w / 2, 1), "w": round(col_w, 1), "y": pt, "h": h, "tip": tip, "cx": x(i)})
    for idx, (k, label) in enumerate(keys):
        pts = [(x(i), y(s[k])) for i, s in enumerate(series)]
        path = "M" + " L".join(f"{a},{b}" for a, b in pts)
        area = f"{path} L{pts[-1][0]},{pt + h} L{pts[0][0]},{pt + h} Z" if pts else ""
        out["series"].append({"key": k, "label": label, "path": path, "area": area if idx == 0 else "", "idx": idx,
                              "last": pts[-1] if pts else None})
    out["baseline"] = pt + h
    return out


# ───────────────────────── سطل زباله و «نیازمند اقدام» ─────────────────────────
def _soft_modules():
    return [m for m in REGISTRY.values() if _has_field(m.model, "deleted_at")]


def trash_count():
    """تعداد کل موارد سطل زباله (کش ۶۰ ثانیه‌ای؛ با هر حذف/بازیابی `bump_trash` آن را تازه می‌کند)."""
    def build():
        return sum(m.model._base_manager.filter(deleted_at__isnull=False).count() for m in _soft_modules())

    return cache.get_or_set("dash:trash_count", build, 60)


def bump_trash():
    cache.delete("dash:trash_count")


def trash_rows(module_key=None, limit=300):
    """موارد سطل زباله، تازه‌ترین بالا: [{module, obj, pk, title, deleted_at, deleted_by, files, size}]"""
    from apps.core.models import Attachment

    rows = []
    for m in _soft_modules():
        if module_key and m.key != module_key:
            continue
        qs = m.model._base_manager.filter(deleted_at__isnull=False).order_by("-deleted_at")[:limit]
        objs = list(qs.select_related("updated_by") if _has_field(m.model, "updated_by") else qs)
        if not objs:
            continue
        ct = ContentType.objects.get_for_model(m.model, for_concrete_model=False)
        att = {
            r["object_id"]: r
            for r in Attachment.objects.filter(content_type=ct, object_id__in=[o.pk for o in objs])
            .values("object_id").annotate(n=Count("pk"), s=Sum("file_size")).order_by()
        }
        for o in objs:
            a = att.get(o.pk, {})
            rows.append({
                "module": m, "obj": o, "key": f"{m.key}:{o.pk}", "title": str(o)[:100], "deleted_at": o.deleted_at,
                "deleted_by": getattr(getattr(o, "updated_by", None), "username", ""),
                "files": a.get("n", 0), "size": a.get("s") or 0,
            })
    rows.sort(key=lambda r: r["deleted_at"], reverse=True)
    return rows[:limit]


def _count_alive(module, **flt):
    qs = module.model._base_manager.filter(deleted_at__isnull=True, **flt)
    return qs.count()


def attention_items(user):
    """
    فهرست «نیازمند توجه» برای مدیر: هر مورد {level: bad|warn|info، text، count، url}. فقط چیزهایی که عدد دارند.
    """
    from apps.contact.models import ContactMessage, MessageStatus
    from apps.core.models import Banner, BannerPlacement

    from .models import ActivityLog

    now = timezone.now()
    items = []

    def add(level, text, count, url=""):
        if count:
            items.append({"level": level, "text": text, "count": count, "url": url})

    for m in REGISTRY.values():
        if not _has_field(m.model, "status") or not perms.can_access_module(user, m):
            continue
        url = reverse(f"dashboard:{m.url_name}_list")
        add("warn", f"«{m.title}» در انتظار تأیید شما", _count_alive(m, status=PublishStatus.REVIEW), url + "?status=review")
        add("info", f"«{m.title}» زمان‌بندی‌شده برای انتشار در آینده",
            _count_alive(m, status=PublishStatus.PUBLISHED, published_at__gt=now), url + "?status=published")
        add("info", f"«{m.title}»: پیش‌نویس‌های قدیمی‌تر از ۱۴ روز",
            _count_alive(m, status=PublishStatus.DRAFT, updated_at__lt=now - timedelta(days=14)), url + "?status=draft")
        if _has_field(m.model, "cover_image"):
            add("info", f"«{m.title}» منتشرشده بدون تصویر شاخص",
                _count_alive(m, status=PublishStatus.PUBLISHED, cover_image=""), url + "?status=published")

    add("warn", "پیام تماس خوانده‌نشده", ContactMessage.objects.filter(status=MessageStatus.NEW).count(),
        reverse("dashboard:contact_list") + "?status=new")

    web = REGISTRY.get("webinars")
    if web:
        add("info", "وبینار در ۴۸ ساعت آینده",
            _count_alive(web, status=PublishStatus.PUBLISHED, is_canceled=False, starts_at__gte=now,
                         starts_at__lte=now + timedelta(hours=48)), reverse("dashboard:webinars_list"))
    fest = REGISTRY.get("festivals")
    if fest:
        today = timezone.localdate()
        add("warn", "جشنوارهٔ منتشرشده با مهلت ارسال کمتر از ۷ روز",
            _count_alive(fest, status=PublishStatus.PUBLISHED, submission_deadline__gte=today,
                         submission_deadline__lte=today + timedelta(days=7)), reverse("dashboard:festivals_list"))

    if not Banner.objects.active().filter(placement=BannerPlacement.HOME_HERO).exists():
        items.append({"level": "warn", "text": "اسلایدر صفحهٔ اصلی بنر فعالی ندارد", "count": 0,
                      "url": reverse("dashboard:data_list", args=["banners"])})
    ending = Banner.objects.active().filter(ends_at__isnull=False, ends_at__lte=now + timedelta(days=7)).count()
    add("info", "بنر در ۷ روز آینده منقضی می‌شود", ending, reverse("dashboard:data_list", args=["banners"]))

    failed = ActivityLog.objects.filter(action=ActivityLog.Action.LOGIN_FAILED, created_at__gte=now - timedelta(hours=24)).count()
    add("bad" if failed >= 10 else "info", "ورود ناموفق در ۲۴ ساعت گذشته", failed, reverse("dashboard:activity"))

    add("info", "مورد در سطل زباله (می‌توانید بازیابی یا برای همیشه پاک کنید)", trash_count(), reverse("dashboard:trash"))
    for w in _warnings()[:2]:
        items.append({"level": "bad", "text": w, "count": 0, "url": reverse("dashboard:system")})
    order = {"bad": 0, "warn": 1, "info": 2}
    items.sort(key=lambda i: order[i["level"]])
    return items


def recent_activity(limit=10):
    from .models import ActivityLog

    return list(ActivityLog.objects.exclude(action=ActivityLog.Action.LOGIN_FAILED)[:limit])
