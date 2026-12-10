"""بافر ترافیک در Redis — با Redis ساختگی در حافظه (بدون نیاز به سرور Redis)."""
from datetime import timedelta
from io import StringIO
from unittest import mock

from django.core.cache import cache
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from apps.dashboard import traffic_buffer
from apps.dashboard.models import DailyTraffic, DailyVisitor, PageHitDaily

UA = "Mozilla/5.0 (X11; Linux) Firefox/120"


class FakePipeline:
    def __init__(self, parent):
        self.parent, self.ops = parent, []

    def __getattr__(self, name):
        def queue(*args, **kwargs):
            self.ops.append((name, args, kwargs))
            return self

        return queue

    def execute(self):
        return [getattr(self.parent, n)(*a, **k) for n, a, k in self.ops]


class FakeRedis:
    """فقط دستورهایی که traffic_buffer استفاده می‌کند؛ مقدارها مثل decode_responses=True رشته‌اند."""

    def __init__(self):
        self.hashes, self.sets, self.strings, self.ttls = {}, {}, {}, {}

    def pipeline(self, transaction=False):
        return FakePipeline(self)

    def hincrby(self, key, field, amount=1):
        h = self.hashes.setdefault(key, {})
        h[field] = str(int(h.get(field, 0)) + amount)
        return int(h[field])

    def hset(self, key, field, value):
        self.hashes.setdefault(key, {})[field] = str(value)
        return 1

    def hgetall(self, key):
        return dict(self.hashes.get(key, {}))

    def sadd(self, key, *values):
        s = self.sets.setdefault(key, set())
        before = len(s)
        s.update(values)
        return len(s) - before

    def scard(self, key):
        return len(self.sets.get(key, ()))

    def smembers(self, key):
        return set(self.sets.get(key, ()))

    def srem(self, key, *values):
        self.sets.get(key, set()).difference_update(values)

    def expire(self, key, seconds):
        self.ttls[key] = seconds
        return True

    def set(self, key, value, nx=False, ex=None):
        if nx and key in self.strings:
            return None
        self.strings[key] = value
        return True

    def delete(self, *keys):
        for k in keys:
            self.hashes.pop(k, None)
            self.sets.pop(k, None)
            self.strings.pop(k, None)


@override_settings(TRAFFIC_BUFFER=True, REDIS_URL="redis://fake:6379/1")
class TrafficBufferTests(TestCase):
    def setUp(self):
        cache.clear()
        self.fake = FakeRedis()
        patcher = mock.patch.object(traffic_buffer, "get_client", return_value=self.fake)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.today = timezone.localdate()
        self.hkey = f"tb:{self.today.isoformat()}:h"
        self.vkey = f"tb:{self.today.isoformat()}:v"

    def hit(self, ua=UA, path="/", **extra):
        return Client(HTTP_USER_AGENT=ua, **extra).get(path)

    # ── مسیر درخواست ──
    def test_request_is_buffered_and_does_not_touch_db(self):
        self.hit()
        self.hit()
        self.assertFalse(DailyTraffic.objects.exists())
        self.assertFalse(PageHitDaily.objects.exists())
        self.assertFalse(DailyVisitor.objects.exists())
        h = self.fake.hashes[self.hkey]
        self.assertEqual(h[traffic_buffer.VIEWS_FIELD], "2")
        self.assertEqual(h["p:/"], "2")
        self.assertEqual(self.fake.scard(self.vkey), 1)  # یک بازدیدکنندهٔ یکتا
        self.assertIn(self.today.isoformat(), self.fake.sets[traffic_buffer.DATES_KEY])

    def test_bots_and_dashboard_are_not_buffered(self):
        self.hit(ua="Googlebot/2.1")
        Client().get("/")  # بدون مرورگر
        self.hit(path="/dashboard/")
        self.assertEqual(self.fake.hashes, {})

    def test_redis_outage_never_breaks_the_page(self):
        with mock.patch.object(traffic_buffer, "get_client", side_effect=ConnectionError("down")):
            with self.assertLogs("apps.dashboard.middleware", level="ERROR"):
                resp = self.hit()
        self.assertEqual(resp.status_code, 200)

    @override_settings(TRAFFIC_BUFFER=False)
    def test_buffer_off_writes_directly_like_before(self):
        self.hit()
        self.assertEqual(DailyTraffic.objects.get().views, 1)
        self.assertEqual(self.fake.hashes, {})

    @override_settings(REDIS_URL="")
    def test_buffer_needs_redis_url_even_if_flag_on(self):
        self.assertFalse(traffic_buffer.enabled())
        self.hit()
        self.assertEqual(DailyTraffic.objects.get().views, 1)

    # ── flush ──
    def test_flush_moves_counts_to_db(self):
        self.hit()
        self.hit()
        summary = traffic_buffer.flush()
        self.assertEqual((summary["views"], summary["paths"]), (2, 1))
        row = DailyTraffic.objects.get(date=self.today)
        self.assertEqual((row.views, row.visitors), (2, 1))
        self.assertEqual(PageHitDaily.objects.get(date=self.today, path="/").count, 2)
        self.assertEqual(self.fake.hashes[self.hkey][traffic_buffer.VIEWS_FIELD], "0")  # دقیقاً همان مقدار کم شد

    def test_flush_twice_does_not_double_count(self):
        self.hit()
        traffic_buffer.flush()
        traffic_buffer.flush()
        self.assertEqual(DailyTraffic.objects.get().views, 1)
        self.assertEqual(PageHitDaily.objects.get().count, 1)

    def test_idle_flush_costs_no_queries(self):
        self.hit()
        traffic_buffer.flush()
        with self.assertNumQueries(0):
            traffic_buffer.flush()

    def test_later_hits_add_only_the_delta(self):
        self.hit()
        traffic_buffer.flush()
        self.hit()
        self.hit()
        traffic_buffer.flush()
        self.assertEqual(DailyTraffic.objects.get().views, 3)
        self.assertEqual(PageHitDaily.objects.get().count, 3)

    def test_unique_visitors_counted_once_per_visitor(self):
        self.hit(ua=UA)
        self.hit(ua=UA)
        self.hit(ua="Mozilla/5.0 (Macintosh) Safari/605")
        traffic_buffer.flush()
        row = DailyTraffic.objects.get()
        self.assertEqual((row.views, row.visitors), (3, 2))

    def test_new_visitor_after_flush_raises_unique_count(self):
        self.hit(ua=UA)
        traffic_buffer.flush()
        self.hit(ua="Mozilla/5.0 (Macintosh) Safari/605")
        traffic_buffer.flush()
        self.assertEqual(DailyTraffic.objects.get().visitors, 2)

    def test_flush_adds_to_existing_db_rows(self):
        DailyTraffic.objects.create(date=self.today, views=10, visitors=4)
        PageHitDaily.objects.create(date=self.today, path="/", count=7)
        self.hit()
        traffic_buffer.flush()
        row = DailyTraffic.objects.get()
        self.assertEqual((row.views, row.visitors), (11, 4))  # یکتا هرگز کم نمی‌شود
        self.assertEqual(PageHitDaily.objects.get().count, 8)

    def test_concurrent_flush_is_blocked_by_lock(self):
        self.hit()
        self.fake.set(traffic_buffer.LOCK_KEY, "1")  # flush دیگری در جریان است
        self.assertIsNone(traffic_buffer.flush())
        self.assertFalse(DailyTraffic.objects.exists())
        self.assertEqual(self.fake.hashes[self.hkey][traffic_buffer.VIEWS_FIELD], "1")  # بافر دست‌نخورده
        self.assertIn(traffic_buffer.LOCK_KEY, self.fake.strings)  # قفلِ دیگری را آزاد نمی‌کند

    def test_lock_released_after_success(self):
        self.hit()
        traffic_buffer.flush()
        self.assertNotIn(traffic_buffer.LOCK_KEY, self.fake.strings)

    def test_db_failure_keeps_buffer_and_releases_lock(self):
        self.hit()
        self.hit()
        with mock.patch.object(traffic_buffer, "_bump_by", side_effect=RuntimeError("db down")):
            with self.assertRaises(RuntimeError):
                traffic_buffer.flush()
        self.assertFalse(DailyTraffic.objects.filter(views__gt=0).exists())  # تراکنش برگشت خورد
        self.assertEqual(self.fake.hashes[self.hkey][traffic_buffer.VIEWS_FIELD], "2")  # چیزی از بافر کم نشد
        self.assertNotIn(traffic_buffer.LOCK_KEY, self.fake.strings)
        traffic_buffer.flush()  # بعداً درست منتقل می‌شود، بدون کم‌شماری و بدون دوبار‌شماری
        self.assertEqual(DailyTraffic.objects.get().views, 2)

    def test_old_days_are_flushed_then_removed_from_redis(self):
        old = self.today - timedelta(days=5)
        traffic_buffer.record(old, "/news/", "v1")
        traffic_buffer.record(old, "/news/", "v2")
        traffic_buffer.flush(today=self.today)
        self.assertEqual(DailyTraffic.objects.get(date=old).views, 2)
        self.assertEqual(DailyTraffic.objects.get(date=old).visitors, 2)
        self.assertEqual(PageHitDaily.objects.get(date=old, path="/news/").count, 2)
        self.assertNotIn(f"tb:{old.isoformat()}:h", self.fake.hashes)
        self.assertNotIn(f"tb:{old.isoformat()}:v", self.fake.sets)
        self.assertNotIn(old.isoformat(), self.fake.sets[traffic_buffer.DATES_KEY])

    def test_yesterday_is_kept_one_more_day_for_late_hits(self):
        yesterday = self.today - timedelta(days=1)
        traffic_buffer.record(yesterday, "/", "v1")
        traffic_buffer.flush(today=self.today)
        self.assertIn(f"tb:{yesterday.isoformat()}:h", self.fake.hashes)

    def test_garbage_date_entry_is_dropped(self):
        self.fake.sadd(traffic_buffer.DATES_KEY, "not-a-date")
        traffic_buffer.flush()
        self.assertNotIn("not-a-date", self.fake.sets[traffic_buffer.DATES_KEY])

    def test_paths_are_truncated_to_model_limit(self):
        long_path = "/" + "a" * 300
        traffic_buffer.record(self.today, long_path, "v1")
        traffic_buffer.flush()
        self.assertEqual(PageHitDaily.objects.get().path, long_path[:200])

    def test_every_key_gets_a_ttl(self):
        self.hit()
        self.assertEqual(self.fake.ttls[self.hkey], traffic_buffer.TTL)
        self.assertEqual(self.fake.ttls[self.vkey], traffic_buffer.TTL)

    # ── دستور مدیریتی ──
    def test_command_flushes_and_reports(self):
        self.hit()
        out = StringIO()
        call_command("flush_traffic", stdout=out)
        self.assertEqual(DailyTraffic.objects.get().views, 1)
        self.assertIn("انتقال شد", out.getvalue())

    def test_command_reports_when_locked(self):
        self.fake.set(traffic_buffer.LOCK_KEY, "1")
        out = StringIO()
        call_command("flush_traffic", stdout=out)
        self.assertIn("در جریان", out.getvalue())

    @override_settings(TRAFFIC_BUFFER=False)
    def test_command_is_noop_when_buffer_off(self):
        out = StringIO()
        call_command("flush_traffic", stdout=out)
        self.assertIn("خاموش", out.getvalue())
