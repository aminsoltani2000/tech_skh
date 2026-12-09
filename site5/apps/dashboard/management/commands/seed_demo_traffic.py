import random
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.dashboard.models import DailyTraffic, PageHitDaily


class Command(BaseCommand):
    help = "آمار ترافیک آزمایشی برای دیدن نمودارهای داشبورد (فقط برای توسعه؛ دادهٔ واقعی را خراب نمی‌کند مگر --clear)."

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=60)
        parser.add_argument("--clear", action="store_true", help="پاک‌کردن همهٔ آمار ترافیک")

    def handle(self, *args, **opts):
        if opts["clear"]:
            DailyTraffic.objects.all().delete()
            PageHitDaily.objects.all().delete()
            self.stdout.write(self.style.WARNING("آمار ترافیک پاک شد."))
            return
        rnd = random.Random(7)
        today = timezone.localdate()
        paths = ["/", "/news/", "/webinars/", "/teacher-resources/", "/educational-content/", "/question-bank/",
                 "/festivals/", "/organizations/", "/about/", "/contact/"]
        weights = [30, 18, 14, 10, 9, 7, 5, 4, 2, 1]
        for i in range(opts["days"]):
            d = today - timedelta(days=opts["days"] - 1 - i)
            base = 180 + i * 4 + (60 if d.weekday() in (5, 6, 0, 1, 2) else -50)  # روز کاری پربازدیدتر
            views = max(20, int(base * rnd.uniform(0.7, 1.3)))
            DailyTraffic.objects.update_or_create(date=d, defaults={"views": views, "visitors": int(views * rnd.uniform(0.35, 0.55))})
            for p, w in zip(paths, weights):
                PageHitDaily.objects.update_or_create(date=d, path=p, defaults={"count": max(1, int(views * w / 100 * rnd.uniform(0.8, 1.2)))})
        self.stdout.write(self.style.SUCCESS(f"آمار آزمایشی {opts['days']} روزه ساخته شد."))
