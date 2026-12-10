from django.core.management.base import BaseCommand

from apps.dashboard import traffic_buffer
from apps.dashboard.middleware import prune_traffic


class Command(BaseCommand):
    help = "انتقال شمارنده‌های ترافیک از بافر Redis به دیتابیس (هر دقیقه با cron اجرا شود)."

    def handle(self, *args, **opts):
        if not traffic_buffer.enabled():
            self.stdout.write("بافر ترافیک خاموش است (TRAFFIC_BUFFER یا REDIS_URL تنظیم نشده)؛ کاری انجام نشد.")
            return
        summary = traffic_buffer.flush()
        if summary is None:
            self.stdout.write("flush دیگری در جریان است؛ رد شد.")
            return
        prune_traffic()
        self.stdout.write(self.style.SUCCESS(
            f"انتقال شد: {summary['views']} بازدید، {summary['paths']} نشانی، {summary['days']} روز."
        ))
