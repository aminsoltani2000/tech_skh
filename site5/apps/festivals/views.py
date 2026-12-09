from django.db.models import Q
from django.utils import timezone
from django.utils.decorators import method_decorator

from apps.core.cache import public_cache
from apps.core.forms import UNIT_LOOKUPS
from apps.core.views.public import PublicDetailView, PublicListView

from .forms import FestivalFilterForm
from .models import FestivalPhase
from .selectors import festival_detail_queryset, public_festival_list


@method_decorator(public_cache(300), name="dispatch")
class FestivalListView(PublicListView):
    page_title = "جشنواره‌ها و فراخوان‌ها"
    pagination_key = "festivals"
    filter_form_class = FestivalFilterForm
    filter_lookups = {**UNIT_LOOKUPS, "year": "academic_year__start_year"}
    search_fields = ("title", "summary")
    sort_options = {"newest": ("-published_at", "-id"), "deadline": ("submission_deadline", "id")}
    sort_labels = {"newest": "جدیدترین", "deadline": "نزدیک‌ترین مهلت"}

    def get_base_queryset(self):
        return public_festival_list(self.request.user)

    def apply_custom_filters(self, qs, values):
        phase = values.pop("phase", None)
        today = timezone.localdate()
        if phase == FestivalPhase.RESULTS:
            qs = qs.filter(has_published_results=True)
        elif phase == FestivalPhase.UPCOMING:
            qs = qs.filter(has_published_results=False, starts_on__gt=today)
        elif phase == FestivalPhase.CLOSED:
            qs = qs.filter(has_published_results=False, submission_deadline__lt=today).exclude(starts_on__gt=today)
        elif phase == FestivalPhase.OPEN:
            qs = qs.filter(has_published_results=False).exclude(starts_on__gt=today).filter(
                Q(submission_deadline__isnull=True) | Q(submission_deadline__gte=today)
            )
        return qs, values


class FestivalDetailView(PublicDetailView):
    template_name = "festivals/detail.html"

    def get_queryset(self):
        return festival_detail_queryset(self.request.user)
