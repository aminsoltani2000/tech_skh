"""ثبت فعالیت‌های پنل در دفتر فعالیت (هرگز استثنا نمی‌دهد تا کارِ اصلی را نشکند)."""
import logging

from .models import ActivityLog

logger = logging.getLogger(__name__)
A = ActivityLog.Action


def log(user, action, obj=None, *, module="", detail="", label=None, object_id=None):
    try:
        username = getattr(user, "username", "") if user is not None and getattr(user, "is_authenticated", True) else ""
        ActivityLog.objects.create(
            user=user if user is not None and getattr(user, "pk", None) else None,
            username=(username or "")[:150],
            action=action,
            module=(module or "")[:60],
            object_id=object_id if object_id is not None else getattr(obj, "pk", None),
            object_repr=(label if label is not None else (str(obj) if obj is not None else ""))[:200],
            detail=(detail or "")[:255],
        )
    except Exception:  # noqa: BLE001
        logger.warning("activity log failed", exc_info=True)


def purge_old(days=365):
    from datetime import timedelta

    from django.utils import timezone

    return ActivityLog.objects.filter(created_at__lt=timezone.now() - timedelta(days=days)).delete()[0]


# ───────────────────────── توضیح تغییرات ─────────────────────────
_SECRET_FIELDS = {"password", "password1", "password2", "old_password", "new_password1", "new_password2"}
_CHOICE_FIELDS = {"status", "visibility", "role", "priority", "is_active"}


def _show(field, value):
    """مقدار خوانا برای فیلدهای انتخابی (وضعیت، نقش، ...)؛ برای بقیه None."""
    if isinstance(value, bool):
        return "بله" if value else "خیر"
    if value is None:
        return "—"
    choices = getattr(field, "choices", None)
    if choices:
        try:
            return str(dict((str(k), v) for k, v in choices).get(str(value), value))
        except (TypeError, ValueError):
            return None
    return None


def changes(form, formsets=(), limit=250):
    """
    خلاصهٔ فارسی «چه چیزی تغییر کرد»، مثلاً: «عنوان، وضعیت (پیش‌نویس ← منتشرشده)، پیوست‌ها».
    مقدار گذرواژه هرگز ثبت نمی‌شود و متن‌های بلند (بدنهٔ خبر) فقط با نام فیلد می‌آیند.
    """
    parts = []
    try:
        for name in getattr(form, "changed_data", []):
            field = form.fields.get(name)
            if field is None:
                continue
            label = str(field.label or name)
            if name in _SECRET_FIELDS:
                parts.append("گذرواژه")
                continue
            if name in _CHOICE_FIELDS:
                old = form.initial.get(name)
                if old is None and getattr(form, "instance", None) is not None:
                    old = getattr(form.instance, name, None)
                new = form.cleaned_data.get(name) if hasattr(form, "cleaned_data") else None
                o, n = _show(field, old), _show(field, new)
                if o is not None and n is not None and form.instance.pk:
                    parts.append(f"{label} ({o} ← {n})")
                    continue
            parts.append(label)
        for fs in formsets:
            if fs.has_changed():
                parts.append(str(fs.model._meta.verbose_name_plural))
    except Exception:  # noqa: BLE001 — توضیح تغییرات هرگز نباید ذخیره را بشکند
        logger.warning("activity changes summary failed", exc_info=True)
        return ""
    seen, out = set(), []
    for p in parts:
        if p not in seen:
            seen.add(p)
            out.append(p)
    text = "، ".join(out)
    return text if len(text) <= limit else text[: limit - 1] + "…"
