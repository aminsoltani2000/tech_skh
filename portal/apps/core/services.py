from django.contrib.contenttypes.models import ContentType
from django.db import transaction
from django.db.models import F
from django.utils import timezone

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
    return obj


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
