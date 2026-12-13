"""یک‌بار مصرف: در محتوای ثبت‌شده در دیتابیس، «پرتال» را به «پورتال» اصلاح می‌کند.

    python manage.py fix_portal_spelling --dry-run   # فقط شمارش
    python manage.py fix_portal_spelling             # اعمال

فقط فیلدهای متنی (CharField/TextField) مدل‌های سایت را عوض می‌کند؛ کاربران، نشست‌ها و گزارش مدیریت دست‌نخورده می‌مانند.
"""
from django.apps import apps
from django.core.management.base import BaseCommand
from django.db import connection, models, transaction
from django.db.models import Value
from django.db.models.functions import Replace

OLD, NEW = "پرتال", "پورتال"
SKIP_APPS = {"auth", "sessions", "contenttypes", "admin"}
SKIP_FIELDS = {"password"}


class Command(BaseCommand):
    help = "اصلاح املای «پرتال» به «پورتال» در محتوای دیتابیس"

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="فقط تعداد رکوردها را نشان بده")

    @transaction.atomic
    def handle(self, *args, **opts):
        total = 0
        tables = set(connection.introspection.table_names())
        for model in apps.get_models():
            if model._meta.app_label in SKIP_APPS or model._meta.proxy or not model._meta.managed \
                    or model._meta.db_table not in tables:
                continue
            with connection.cursor() as cur:
                columns = {c.name for c in connection.introspection.get_table_description(cur, model._meta.db_table)}
            for field in model._meta.get_fields():
                if getattr(field, "column", None) not in columns:
                    continue  # دیتابیس هنوز migrate نشده؛ اول `python manage.py migrate`
                if not isinstance(field, (models.CharField, models.TextField)) or field.name in SKIP_FIELDS:
                    continue
                if getattr(field, "choices", None):
                    continue
                qs = model._default_manager.filter(**{f"{field.name}__contains": OLD})
                n = qs.count()
                if not n:
                    continue
                if not opts["dry_run"]:
                    qs.update(**{field.name: Replace(field.name, Value(OLD), Value(NEW))})
                total += n
                self.stdout.write(f"{model._meta.label}.{field.name}: {n}")
        verb = "یافت شد" if opts["dry_run"] else "اصلاح شد"
        self.stdout.write(self.style.SUCCESS(f"{total} مورد {verb}."))
