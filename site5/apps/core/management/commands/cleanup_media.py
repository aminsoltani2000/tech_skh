from django.core.management.base import BaseCommand

from apps.core import trash


class Command(BaseCommand):
    help = "فایل‌های رسانه‌ای را که هیچ رکوردی به آن‌ها اشاره نمی‌کند پیدا (و با --delete پاک) می‌کند."

    def add_arguments(self, parser):
        parser.add_argument("--delete", action="store_true", help="به‌جای فقط گزارش، پاک کن")
        parser.add_argument("--min-age-hours", type=int, default=24, help="فایل‌های جوان‌تر دست نمی‌خورند")

    def handle(self, *args, **opts):
        orphans = trash.find_orphan_media(opts["min_age_hours"])
        total = sum(s for _, s in orphans)
        for rel, size in orphans[:50]:
            self.stdout.write(f"  {rel}  ({size} B)")
        if len(orphans) > 50:
            self.stdout.write(f"  … و {len(orphans) - 50} فایل دیگر")
        self.stdout.write(f"{len(orphans)} فایل بلااستفاده، جمعاً {total} بایت.")
        if opts["delete"] and orphans:
            n, size = trash.delete_orphan_media(opts["min_age_hours"])
            self.stdout.write(self.style.SUCCESS(f"{n} فایل پاک شد ({size} بایت)."))
        elif orphans:
            self.stdout.write("برای پاک‌کردن: python manage.py cleanup_media --delete")
