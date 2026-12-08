from apps.core.selectors import content_detail, content_list

from .models import EducationalContent


def public_content_list(user):
    return content_list(EducationalContent.objects.visible_to(user).select_related("course__stage", "grade"))


def content_detail_queryset(user):
    return content_detail(
        EducationalContent.objects.visible_to(user).select_related("course__stage", "grade", "study_field", "chapter", "topic")
    ).prefetch_related("organizations", "groups")


def related_content(obj, user, limit=4):
    return (
        public_content_list(user).filter(course_id=obj.course_id).exclude(pk=obj.pk).order_by("-published_at", "-id")[:limit]
    )
