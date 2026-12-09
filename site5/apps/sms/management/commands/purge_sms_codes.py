from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.sms.models import LoginCode


class Command(BaseCommand):
    help = "کدهای ورود پیامکی منقضی/مصرف‌شده‌ی قدیمی‌تر از N ساعت را پاک می‌کند."

    def add_arguments(self, parser):
        parser.add_argument("--hours", type=int, default=24)

    def handle(self, *args, **opts):
        n, _ = LoginCode.objects.filter(created_at__lt=timezone.now() - timedelta(hours=opts["hours"])).delete()
        self.stdout.write(self.style.SUCCESS(f"{n} کد قدیمی پاک شد."))
