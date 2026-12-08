from django.utils.decorators import method_decorator

from apps.core.cache import public_cache
from apps.core.forms import UNIT_LOOKUPS
from apps.core.views.public import PublicDetailView, PublicListView

from .forms import ResourceFilterForm
from .selectors import public_resource_list, related_resources, resource_detail_queryset


@method_decorator(public_cache(300), name="dispatch")
class ResourceListView(PublicListView):
    page_title = "آموزش معلمان"
    pagination_key = "teacher_resources"
    filter_form_class = ResourceFilterForm
    filter_lookups = {**UNIT_LOOKUPS, "stage": "stages", "course": "courses"}
    search_fields = ("title", "summary", "body")
    sort_options = {"newest": ("-published_at", "-id"), "popular": ("-view_count", "-id")}
    sort_labels = {"newest": "جدیدترین", "popular": "پربازدیدترین"}

    def get_base_queryset(self):
        return public_resource_list(self.request.user)


class ResourceDetailView(PublicDetailView):
    template_name = "teacher_resources/detail.html"

    def get_queryset(self):
        return resource_detail_queryset(self.request.user)

    def get_related(self, obj):
        return {"related_items": list(related_resources(obj, self.request.user))}
