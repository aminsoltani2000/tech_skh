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
