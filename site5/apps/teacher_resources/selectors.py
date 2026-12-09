from apps.core.selectors import content_detail, content_list

from .models import TeacherResource


def public_resource_list(user):
    return content_list(TeacherResource.objects.visible_to(user).select_related("category"))


def latest_resources(user):
    return public_resource_list(user).order_by("-published_at", "-id")


def resource_detail_queryset(user):
    return content_detail(TeacherResource.objects.visible_to(user).select_related("category")).prefetch_related(
        "stages", "courses__stage", "organizations", "groups"
    )


def related_resources(obj, user, limit=4):
    qs = public_resource_list(user).exclude(pk=obj.pk)
    if obj.category_id:
        qs = qs.filter(category_id=obj.category_id)
    return qs.order_by("-published_at", "-id")[:limit]
