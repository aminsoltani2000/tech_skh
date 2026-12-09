from django.conf import settings
from django.core.management.base import BaseCommand

from apps.core import trash


class Command(BaseCommand):
    help = "موارد سطل زباله که بیش از N روز مانده‌اند را برای همیشه (همراه فایل‌هایشان) پاک می‌کند؛ و فعالیت‌های قدیمی‌تر از ۱ سال را هم."

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=settings.TRASH_PURGE_DAYS)
        parser.add_argument("--keep-activity-days", type=int, default=365)

    def handle(self, *args, **opts):
        from apps.dashboard import activity

        n = trash.purge_old_trash(opts["days"])
        m = activity.purge_old(opts["keep_activity_days"])
        self.stdout.write(self.style.SUCCESS(f"{n} مورد از سطل زباله و {m} سطر قدیمی دفتر فعالیت پاک شد."))
