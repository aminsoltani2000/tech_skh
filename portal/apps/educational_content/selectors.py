from apps.core.selectors import content_detail, content_list, with_download_total

from .models import EducationalContent


def public_content_list(user):
    return with_download_total(
        content_list(EducationalContent.objects.visible_to(user).select_related("course__stage", "grade", "study_field"))
    )


def content_detail_queryset(user):
    return with_download_total(content_detail(
        EducationalContent.objects.visible_to(user).select_related("course__stage", "grade", "study_field", "chapter", "topic")
    ).prefetch_related("organizations", "groups"))


def related_content(obj, user, limit=4):
    return (
        public_content_list(user).filter(course_id=obj.course_id).exclude(pk=obj.pk).order_by("-published_at", "-id")[:limit]
    )
