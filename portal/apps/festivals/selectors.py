from django.db.models import Exists, OuterRef, Prefetch

from apps.core.selectors import content_detail, content_list, public_attachments_prefetch

from .models import Festival, FestivalResult


def _annotated(qs):
    published_results = FestivalResult.objects.filter(festival=OuterRef("pk"), is_published=True)
    return qs.annotate(has_published_results=Exists(published_results))


def public_festival_list(user):
    return content_list(_annotated(Festival.objects.visible_to(user)).select_related("academic_year"))


def festival_detail_queryset(user):
    results = Prefetch(
        "results",
        queryset=FestivalResult.objects.filter(is_published=True).order_by("order", "-published_at").prefetch_related(
            public_attachments_prefetch()
        ),
        to_attr="published_results",
    )
    return content_detail(_annotated(Festival.objects.visible_to(user)).select_related("academic_year")).prefetch_related(
        results, "stages", "organizations", "groups"
    )
