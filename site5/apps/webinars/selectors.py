from django.db.models import Prefetch
from django.utils import timezone

from apps.core.selectors import content_detail, content_list

from .models import Webinar, WebinarParticipant


def _people_prefetch():
    return Prefetch(
        "webinar_participants",
        queryset=WebinarParticipant.objects.select_related("person").order_by("role", "order", "id"),
        to_attr="people",
    )


def public_webinar_list(user):
    return content_list(Webinar.objects.visible_to(user)).prefetch_related(_people_prefetch())


def upcoming_webinars(user):
    return public_webinar_list(user).filter(is_canceled=False, starts_at__gt=timezone.now()).order_by("starts_at", "id")


def live_or_upcoming_webinars(user):
    """وبینارهای در حال برگزاری + پیش‌رو (برای صفحهٔ اصلی)، نزدیک‌ترین اول."""
    return public_webinar_list(user).filter(is_canceled=False, ends_at__gte=timezone.now()).order_by("starts_at", "id")


def webinar_detail_queryset(user):
    return content_detail(Webinar.objects.visible_to(user)).prefetch_related(
        _people_prefetch(), "stages", "organizations", "groups"
    )


def related_webinars(obj, user, limit=4):
    return public_webinar_list(user).exclude(pk=obj.pk).order_by("-starts_at", "-id")[:limit]
