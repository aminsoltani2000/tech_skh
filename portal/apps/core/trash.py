"""
سطل زباله، بازیابی، حذف دائمی (همراه همهٔ فایل‌ها) و یافتن فایل‌های بلااستفادهٔ رسانه.

* حذف عادی «نرم» است (`deleted_at`)؛ رکورد و فایل‌ها می‌مانند تا مدیر بتواند بازیابی کند.
* `purge_object` رکورد را برای همیشه پاک می‌کند و هر چیز وابسته به آن را هم: پیوست‌ها (با فایل‌ها)، تصویر شاخص،
  راه‌های ارتباطی، ریدایرکت‌های اسلاگ، شمارندهٔ بازدید و تصاویری که با ویرایشگر داخل متن گذاشته شده‌اند.
* `find_orphan_media` فایل‌هایی را پیدا می‌کند که هیچ رکوردی به آن‌ها اشاره نمی‌کند (مثلاً بعد از خطاهای قدیمی).
"""
import logging
import os
import re
import time
from datetime import timedelta
from pathlib import Path

from django.apps import apps
from django.conf import settings
from django.contrib.contenttypes.models import ContentType
from django.core.files.storage import default_storage
from django.db import models, transaction
from django.utils import timezone

from .fields import RichTextField
from .images import base_name_of_variant, delete_variants

logger = logging.getLogger(__name__)

EDITOR_DIR = "editor"  # تصاویری که از داخل ویرایشگر متن بارگذاری می‌شوند: media/editor/سال/ماه/uuid.ext


# ───────────────────────── تصاویر داخل متن ─────────────────────────
def _media_re():
    prefix = "/" + settings.MEDIA_URL.strip("/") + "/"
    return re.compile(re.escape(prefix) + r"([^\s\"'<>)?#]+)")


def editor_refs(html):
    """نام فایل‌های media/editor/... که در این HTML استفاده شده‌اند."""
    if not html:
        return set()
    return {n for n in _media_re().findall(html) if n.startswith(EDITOR_DIR + "/")}


def _richtext_fields(model):
    return [f for f in model._meta.get_fields() if isinstance(f, RichTextField)]


def collect_editor_files(obj):
    out = set()
    for f in _richtext_fields(type(obj)):
        out |= editor_refs(getattr(obj, f.name, ""))
    return out


def _all_richtext_models():
    return [(m, _richtext_fields(m)) for m in apps.get_models() if _richtext_fields(m)]


def is_referenced_in_text(name):
    """آیا هنوز جایی از متن‌های غنی به این فایل اشاره می‌کند؟"""
    for model, fields in _all_richtext_models():
        cond = models.Q()
        for f in fields:
            cond |= models.Q(**{f"{f.name}__contains": name})
        if model._base_manager.filter(cond).exists():
            return True
    return False


# ───────────────────────── اطلاعات فایل‌های یک رکورد ─────────────────────────
def _file_size(f):
    try:
        return f.size if f and f.name else 0
    except (OSError, ValueError):
        return 0


def object_files_info(obj):
    """(تعداد فایل، مجموع بایت) از تصویر شاخص/فیلدهای فایل + پیوست‌ها + تصاویر داخل متن."""
    from .models import Attachment

    count = size = 0
    for f in type(obj)._meta.get_fields():
        if isinstance(f, models.FileField):
            fv = getattr(obj, f.name)
            if fv and fv.name:
                count += 1
                size += _file_size(fv)
    ct = ContentType.objects.get_for_model(obj, for_concrete_model=False)
    for a in Attachment.objects.filter(content_type=ct, object_id=obj.pk):
        if a.file:
            count += 1
            size += a.file_size or _file_size(a.file)
    for name in collect_editor_files(obj):
        try:
            size += default_storage.size(name)
            count += 1
        except (OSError, ValueError, NotImplementedError):
            pass
    return count, size


# ───────────────────────── بازیابی و حذف دائمی ─────────────────────────
def restore_object(obj, user=None):
    obj.deleted_at = None
    fields = ["deleted_at", "updated_at"]
    if user is not None and hasattr(obj, "updated_by_id"):
        obj.updated_by = user
        fields.append("updated_by")
    obj.save(update_fields=fields)
    return obj


def purge_object(obj):
    """حذف قطعی رکورد و همهٔ وابسته‌ها و فایل‌ها. اگر چیزی با PROTECT به آن وصل باشد ProtectedError می‌دهد و هیچ تغییری نمی‌ماند."""
    from .models import Attachment, ContactChannel, SlugRedirect, ViewDaily

    ct = ContentType.objects.get_for_model(obj, for_concrete_model=False)
    editor_files = collect_editor_files(obj)
    with transaction.atomic():
        for model in (SlugRedirect, ViewDaily, ContactChannel):
            model.objects.filter(content_type=ct, **({"object_id": obj.pk})).delete()
        Attachment.objects.filter(content_type=ct, object_id=obj.pk).delete()  # سیگنال، فایل‌ها را بعد از commit پاک می‌کند
        obj.delete()
        for name in editor_files:
            if not is_referenced_in_text(name):
                transaction.on_commit(lambda n=name: _delete_quietly(n))


def _delete_quietly(name):
    try:
        default_storage.delete(name)
    except Exception:  # noqa: BLE001
        logger.warning("could not delete %s", name, exc_info=True)
    delete_variants(default_storage, name)


# ───────────────────────── فایل‌های بلااستفاده ─────────────────────────
def _referenced_media_names():
    names = set()
    for model in apps.get_models():
        fields = [f.name for f in model._meta.get_fields() if isinstance(f, models.FileField)]
        for fname in fields:
            names.update(
                n for n in model._base_manager.exclude(**{fname: ""}).values_list(fname, flat=True).iterator() if n
            )
    for model, fields in _all_richtext_models():
        for fname in (f.name for f in fields):
            for body in model._base_manager.exclude(**{fname: ""}).values_list(fname, flat=True).iterator():
                names |= editor_refs(body)
    return names


def find_orphan_media(min_age_hours=24):
    """
    [(مسیر نسبی، بایت)] فایل‌هایی که هیچ رکوردی به آن‌ها اشاره نمی‌کند. فایل‌های جوان‌تر از `min_age_hours` ساعت
    نادیده گرفته می‌شوند (مثلاً تصویری که الان در ویرایشگر گذاشته شده و هنوز ذخیره نشده).
    """
    root = Path(settings.MEDIA_ROOT)
    if not root.is_dir():
        return []
    referenced = {n.replace("\\", "/") for n in _referenced_media_names()}
    cutoff = time.time() - min_age_hours * 3600
    out = []
    for dirpath, _dirs, files in os.walk(root):
        for fn in files:
            full = Path(dirpath) / fn
            rel = full.relative_to(root).as_posix()
            try:
                st = full.stat()
            except OSError:
                continue
            if rel in referenced or st.st_mtime >= cutoff:
                continue
            if base_name_of_variant(rel) in referenced:    # نسخهٔ کوچکِ یک تصویر در حال استفاده، بلااستفاده نیست
                continue
            out.append((rel, st.st_size))
    return sorted(out)


def delete_orphan_media(min_age_hours=24):
    """فایل‌های بلااستفاده را پاک می‌کند؛ (تعداد، بایت) را برمی‌گرداند."""
    n = total = 0
    for rel, size in find_orphan_media(min_age_hours):
        try:
            default_storage.delete(rel)
            n += 1
            total += size
        except Exception:  # noqa: BLE001
            logger.warning("could not delete orphan %s", rel, exc_info=True)
    return n, total


def purge_old_trash(days):
    """رکوردهای نرم‌حذف‌شده‌ای که بیش از `days` روز در سطل مانده‌اند را برای همیشه پاک می‌کند. تعداد را برمی‌گرداند."""
    from apps.dashboard.registry import REGISTRY

    cutoff = timezone.now() - timedelta(days=days)
    n = 0
    for module in REGISTRY.values():
        if not any(f.name == "deleted_at" for f in module.model._meta.get_fields()):
            continue
        for obj in module.model._base_manager.filter(deleted_at__isnull=False, deleted_at__lt=cutoff):
            try:
                purge_object(obj)
                n += 1
            except models.ProtectedError:
                logger.warning("trash purge skipped (protected): %s", obj)
    return n
