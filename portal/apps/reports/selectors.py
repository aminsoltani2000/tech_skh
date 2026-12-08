from apps.core.selectors import content_detail, content_list

from .models import Report


def public_report_list(user):
    return content_list(Report.objects.visible_to(user).select_related("category", "academic_year"))


def report_detail_queryset(user):
    return content_detail(Report.objects.visible_to(user).select_related("category", "academic_year")).prefetch_related(
        "organizations", "groups"
    )
