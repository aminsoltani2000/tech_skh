from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.certificates.models import CertAccessLog


class Command(BaseCommand):
    help = "آمار قدیمیِ دریافت/استعلام گواهی (فقط شمارش‌ها، بدون اطلاعات شخصی) را پاک می‌کند. در cron هفتگی اجرا کنید."

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=180, help="رکوردهای قدیمی‌تر از این تعداد روز پاک می‌شود")

    def handle(self, *args, **opts):
        n, _ = CertAccessLog.objects.filter(created_at__lt=timezone.now() - timedelta(days=opts["days"])).delete()
        self.stdout.write(f"{n} رکورد آمار پاک شد.")
