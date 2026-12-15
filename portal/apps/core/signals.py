"""
پاک‌سازی خودکار فایل‌های فیزیکی (تا فایل یتیم روی دیسک نماند):

* با حذف قطعی هر رکورد، همهٔ فایل‌های آن (تصویر شاخص، پیوست‌ها، بنر، عکس افراد و ...) پاک می‌شود.
* با جایگزین‌کردن یک تصویر/فایل در ویرایش، فایل قدیمی پاک می‌شود.
پاک‌شدن فایل‌ها بعد از موفقیت Transaction انجام می‌شود؛ اگر ذخیره شکست بخورد هیچ فایلی از بین نمی‌رود.
"""
import logging

from django.db import models, transaction
from django.db.models.signals import post_delete, post_save, pre_save

logger = logging.getLogger(__name__)

FILE_FIELDS = {}  # {مدل: [نام فیلدهای فایل]}


def _safe_delete(storage, name):
    try:
        storage.delete(name)
    except Exception:  # noqa: BLE001 — پاک‌سازی نباید درخواست را بشکند
        logger.warning("could not delete media file %s", name, exc_info=True)
    from .images import delete_variants

    delete_variants(storage, name)   # نسخه‌های کوچک تصویر (اگر بود)


def _delete_after_commit(storage, name):
    if name:
        transaction.on_commit(lambda: _safe_delete(storage, name))


def delete_replaced_files(sender, instance, raw=False, update_fields=None, **kwargs):
    """فایل قدیمی فیلدهایی که با فایل دیگری عوض یا پاک شده‌اند."""
    if raw or instance.pk is None:
        return
    names = [n for n in FILE_FIELDS.get(sender, ()) if update_fields is None or n in update_fields]
    if not names:
        return
    old = sender._base_manager.filter(pk=instance.pk).values(*names).first()
    if not old:
        return
    for n in names:
        current = getattr(instance, n)
        if old[n] and old[n] != (current.name or ""):
            _delete_after_commit(current.storage, old[n])


def delete_files_of_deleted(sender, instance, **kwargs):
    for n in FILE_FIELDS.get(sender, ()):
        f = getattr(instance, n)
        if f and f.name:
            _delete_after_commit(f.storage, f.name)


def build_cover_variants(sender, instance, raw=False, update_fields=None, **kwargs):
    """بعد از ذخیرهٔ موفق، نسخه‌های کوچک تصویر شاخص ساخته می‌شود (فقط اگر تصویر تازه یا نسخه‌ها ناقص باشد)."""
    if raw or (update_fields is not None and "cover_image" not in update_fields):
        return
    f = getattr(instance, "cover_image", None)
    if not f or not f.name:
        return
    from .images import ensure_variants

    transaction.on_commit(lambda: ensure_variants(f))


def connect_file_cleanup():
    from django.apps import apps

    for model in apps.get_models():
        names = [f.name for f in model._meta.get_fields() if isinstance(f, models.FileField)]
        if not names:
            continue
        FILE_FIELDS[model] = names
        pre_save.connect(delete_replaced_files, sender=model, dispatch_uid=f"file_replace_{model._meta.label}")
        post_delete.connect(delete_files_of_deleted, sender=model, dispatch_uid=f"file_delete_{model._meta.label}")
        if "cover_image" in names:
            post_save.connect(build_cover_variants, sender=model, dispatch_uid=f"cover_variants_{model._meta.label}")


# ───── ابطال خودکار کش عمومی با هر تغییر در محتوا ─────
_SKIP = {"ViewDaily", "ContactMessage", "SlugRedirect", "Session", "LogEntry", "Permission", "ContentType"}


def connect_cache_invalidation():
    from django.apps import apps
    from .cache import bump_version

    for model in apps.get_models():
        if model._meta.app_label in {"admin", "sessions", "contenttypes", "auth"} or model.__name__ in _SKIP:
            continue
        post_save.connect(bump_version, sender=model, dispatch_uid=f"bump_{model._meta.label}_save")
        post_delete.connect(bump_version, sender=model, dispatch_uid=f"bump_{model._meta.label}_del")
