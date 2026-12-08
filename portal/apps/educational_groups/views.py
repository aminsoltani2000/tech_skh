from django.shortcuts import get_object_or_404
from django.utils.decorators import method_decorator

from apps.core.cache import public_cache
from apps.core.views.public import PublicDetailView, PublicListView
from apps.curriculum.models import Stage

from .forms import GroupFilterForm
from .selectors import group_activity, group_detail_queryset, public_groups


@method_decorator(public_cache(300), name="dispatch")
class GroupListView(PublicListView):
    page_title = "گروه‌های درسی"
    pagination_key = "groups"
    filter_form_class = GroupFilterForm
    filter_lookups = {"stage": "stage", "active": "is_active"}
    search_fields = ("name", "summary")
    sort_options = {"newest": ("stage__order", "order", "name", "id")}
    sort_labels = {"newest": "پیش‌فرض"}
    template_name = "educational_groups/list.html"

    def get_base_queryset(self):
        return public_groups(self.request.user)

    def apply_custom_filters(self, qs, values):
        if "active" in values:
            values["active"] = values["active"] == "1"
        return qs, values


class StageGroupListView(GroupListView):
    """/organizations/educational-groups/level/<stage>/ — گروه‌های یک مقطع (قابل ایندکس)."""

    def get_base_queryset(self):
        self.stage = get_object_or_404(Stage, slug=self.kwargs["slug"], is_active=True)
        self.page_title = f"گروه‌های درسی {self.stage.name}"
        return super().get_base_queryset().filter(stage=self.stage)


class GroupDetailView(PublicDetailView):
    template_name = "educational_groups/detail.html"

    def get_queryset(self):
        return group_detail_queryset(self.request.user)

    def get_related(self, obj):
        user = self.request.user
        members = obj.active_members
        head = next((m for m in members if m.role == "head"), None)
        return {
            "head_member": head,
            "members": [m for m in members if m is not head],
            "activity": group_activity(obj, user),
            "similar_groups": list(obj.similar_groups()),
        }
