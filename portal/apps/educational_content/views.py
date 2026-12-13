from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils.decorators import method_decorator

from apps.core.cache import public_cache
from apps.core.forms import UNIT_LOOKUPS
from apps.core.views.public import PublicDetailView, PublicListView
from apps.curriculum.models import Course, Grade

from .forms import ContentFilterForm
from .selectors import content_detail_queryset, public_content_list, related_content


@method_decorator(public_cache(300), name="dispatch")
class ContentListView(PublicListView):
    page_title = "بانک محتوای آموزشی"
    pagination_key = "educational_content"
    filter_form_class = ContentFilterForm
    filter_lookups = {**UNIT_LOOKUPS, "stage": "course__stage"}
    search_fields = ("title", "summary")
    sort_options = {"newest": ("-published_at", "-id"), "popular": ("-view_count", "-id"), "downloads": ("-total_downloads", "-id")}
    sort_labels = {"newest": "جدیدترین", "popular": "پربازدیدترین", "downloads": "پردانلودترین"}
    card_template = "educational_content/_card.html"

    def get_base_queryset(self):
        return public_content_list(self.request.user)


class SubjectContentListView(ContentListView):
    """/educational-content/subjects/<stage>/<course>/ — صفحهٔ فرودِ هر درس (قابل ایندکس)."""

    def get_base_queryset(self):
        self.course = get_object_or_404(Course.objects.select_related("stage"), stage__slug=self.kwargs["stage_slug"], slug=self.kwargs["slug"], is_active=True)
        self.page_title = f"محتوای آموزشی {self.course.name} — {self.course.stage.name}"
        return super().get_base_queryset().filter(course=self.course)


class GradeContentListView(ContentListView):
    """/educational-content/grades/<stage>/<grade>/"""

    def get_base_queryset(self):
        self.grade = get_object_or_404(Grade.objects.select_related("stage"), stage__slug=self.kwargs["stage_slug"], slug=self.kwargs["slug"])
        self.page_title = f"محتوای آموزشی پایهٔ {self.grade.name} — {self.grade.stage.name}"
        return super().get_base_queryset().filter(grade=self.grade)


class ContentDetailView(PublicDetailView):
    template_name = "educational_content/detail.html"

    def get_queryset(self):
        return content_detail_queryset(self.request.user)

    def get_related(self, obj):
        primary = next((a for a in obj.public_attachments if a.is_primary), None)
        return {"related_items": list(related_content(obj, self.request.user)), "primary_attachment": primary,
                "related_card": "educational_content/_card.html"}
