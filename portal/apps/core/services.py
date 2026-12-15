from django.contrib.contenttypes.models import ContentType
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from .images import delete_variants
from .models import PublishStatus, ViewDaily


def record_view(obj):
    """
    یک بازدید ثبت می‌کند (اتمیک، بدون شرایط رقابتی):
    شمارندهٔ کل روی خود شیء + شمارندهٔ روزانه برای گزارش‌ها.
    فیلتر ربات/تکراری‌بودن در لایهٔ view اعمال می‌شود.
    """
    ct = ContentType.objects.get_for_model(obj, for_concrete_model=False)
    today = timezone.localdate()
    row, created = ViewDaily.objects.get_or_create(
        content_type=ct, object_id=obj.pk, date=today, defaults={"count": 1}
    )
    if not created:
        ViewDaily.objects.filter(pk=row.pk).update(count=F("count") + 1)
    if hasattr(obj, "view_count"):
        type(obj)._base_manager.filter(pk=obj.pk).update(view_count=F("view_count") + 1)


@transaction.atomic
def save_with_formsets(*, user, form, formsets=()):
    """
    ذخیرهٔ اتمیک شیء اصلی + همهٔ formsetها (پیوست، گزینه، مدرس، ...).
    اگر هر مرحله خطا بدهد، هیچ‌چیز ذخیره نمی‌شود. (فایل‌های فیزیکی خارج از Transaction‌اند؛
    پاک‌سازی آن‌ها با سیگنال حذف Attachment انجام می‌شود.)
    """
    try:
        obj = form.save(commit=False)
        if obj.pk is None and hasattr(obj, "created_by_id"):
            obj.created_by = user
        if hasattr(obj, "updated_by_id"):
            obj.updated_by = user
        obj.save()
        form.save_m2m()
        for formset in formsets:
            formset.instance = obj
            formset.save()
    except BaseException:
        _discard_new_files(form, formsets)  # تراکنش برمی‌گردد؛ فایل‌هایی که همین درخواست روی دیسک نوشته بی‌صاحب نمانند
        raise
    return obj


def _discard_new_files(form, formsets):
    """فایل‌های تازه‌بارگذاری‌شدهٔ همین درخواست (که روی دیسک نوشته شده‌اند) را پس از شکست ذخیره پاک می‌کند."""
    import logging

    from django.db.models import FileField

    log = logging.getLogger(__name__)
    forms_ = [form, *(f for fs in formsets for f in getattr(fs, "forms", ()))]
    for fm in forms_:
        inst = getattr(fm, "instance", None)
        if inst is None:
            continue
        for fld in inst._meta.fields:
            if not isinstance(fld, FileField) or fld.name not in getattr(fm, "changed_data", ()):
                continue
            ff = getattr(inst, fld.name, None)
            if ff and getattr(ff, "_committed", False) and ff.name:
                try:
                    ff.storage.delete(ff.name)
                    delete_variants(ff.storage, ff.name)
                except Exception:  # noqa: BLE001
                    log.warning("حذف فایل یتیم ممکن نشد: %s", ff.name)


def set_status(obj, user, status):
    obj.status = status
    obj.updated_by = user
    if status == PublishStatus.PUBLISHED and not obj.published_at:
        obj.published_at = timezone.now()
    obj.save()
    return obj


def soft_delete(obj, user):
    obj.soft_delete(user)
    return obj
