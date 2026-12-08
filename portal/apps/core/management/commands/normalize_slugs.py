"""
اسلاگ‌های غیر ASCII قدیمی (فارسی) را به اسلاگ ASCII تبدیل می‌کند (برای دیتابیس‌های ساخته‌شده پیش از استاندارد URL).
    python manage.py normalize_slugs --dry-run    # فقط گزارش
    python manage.py normalize_slugs
پس از اجرا، اسلاگ‌های دلخواه انگلیسی را از پنل ویرایش کنید؛ آدرس قبلی (برای محتوا) ۳۰۱ می‌شود.
"""
from django.apps import apps
from django.core.management.base import BaseCommand
from django.db import transaction

from apps.core.utils import generate_unique_slug


class Command(BaseCommand):
    help = "تبدیل اسلاگ‌های غیر ASCII به ASCII"

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true")

    @transaction.atomic
    def handle(self, *args, **opts):
        changed = 0
        for model in apps.get_models():
            if not model.__module__.startswith("apps."):
                continue
            try:
                field = model._meta.get_field("slug")
            except Exception:  # noqa: BLE001
                continue
            if model._meta.unique_together or any("slug" in getattr(c, "fields", ()) for c in model._meta.constraints):
                scope = lambda o: model._base_manager.filter(**{k: getattr(o, k) for k in ("stage_id",) if hasattr(o, k)})  # noqa: E731
            else:
                scope = lambda o: None  # noqa: E731
            for obj in model._base_manager.all():
                if obj.slug and not obj.slug.isascii():
                    new = generate_unique_slug(obj, getattr(obj, getattr(obj, "slug_source", "name"), obj.slug), scope(obj))
                    self.stdout.write(f"{model.__name__}#{obj.pk}: {obj.slug} → {new}")
                    changed += 1
                    if not opts["dry_run"]:
                        obj.slug = new
                        obj.save()
        self.stdout.write(self.style.SUCCESS(f"{changed} اسلاگ {'قابل تغییر' if opts['dry_run'] else 'تغییر کرد'}."))
