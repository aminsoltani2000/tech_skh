"""ساخت نسخه‌های کوچک (WebP) برای تصویرهای شاخصِ موجود (یک‌بار بعد از به‌روزرسانی؛ تصویرهای تازه خودکار ساخته می‌شوند)."""
from django.apps import apps
from django.core.management.base import BaseCommand
from django.db import models

from apps.core.images import ensure_variants


class Command(BaseCommand):
    help = "نسخه‌های کوچک WebP (۴۰۰، ۸۰۰ و ۱۲۰۰ پیکسل) تصویرهای شاخص را می‌سازد. فایل اصلی دست نمی‌خورد."

    def handle(self, *args, **opts):
        done = failed = 0
        for model in apps.get_models():
            if not any(isinstance(f, models.FileField) and f.name == "cover_image" for f in model._meta.get_fields()):
                continue
            qs = model._base_manager.exclude(cover_image="").only("pk", "cover_image")
            for obj in qs.iterator():
                if ensure_variants(obj.cover_image):
                    done += 1
                else:
                    failed += 1
                    self.stdout.write(f"  ساخته نشد: {model._meta.label} #{obj.pk} ({obj.cover_image.name})")
        self.stdout.write(self.style.SUCCESS(f"{done} تصویر آماده است" + (f"، {failed} مورد ساخته نشد." if failed else ".")))
