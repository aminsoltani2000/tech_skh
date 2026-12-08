from django.core.management.base import BaseCommand

from apps.dashboard.middleware import prune_traffic


class Command(BaseCommand):
    help = "پاک‌سازی دادهٔ موقت و قدیمی آمار ترافیک (می‌توان روزانه با cron اجرا کرد؛ خودکار هم انجام می‌شود)."

    def add_arguments(self, parser):
        parser.add_argument("--keep-days", type=int, default=None, help="نگه‌داری آمار هر صفحه (پیش‌فرض ۴۰۰ روز)")

    def handle(self, *args, **opts):
        prune_traffic(keep_days=opts["keep_days"])
        self.stdout.write(self.style.SUCCESS("انجام شد."))
