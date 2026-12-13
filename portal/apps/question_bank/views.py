from django.shortcuts import get_object_or_404
from django.utils.decorators import method_decorator
from django.views.generic import DetailView

from apps.core.cache import public_cache
from apps.core.views.public import PublicListView, SeoMixin, ViewCountMixin
from apps.curriculum.models import Course

from .forms import QuestionFilterForm
from .selectors import public_question_list, question_detail_queryset


@method_decorator(public_cache(300), name="dispatch")
class QuestionListView(PublicListView):
    page_title = "بانک سؤالات"
    pagination_key = "question_bank"
    filter_form_class = QuestionFilterForm
    filter_lookups = {"stage": "course__stage"}
    search_fields = ("title", "summary", "source", "text")
    sort_options = {
        "newest": ("-created_at", "-id"), "oldest": ("created_at", "id"),
        "popular": ("-view_count", "-id"), "downloads": ("-total_downloads", "-id"),
    }
    sort_labels = {"newest": "جدیدترین", "oldest": "قدیمی‌ترین", "popular": "پربازدیدترین", "downloads": "پردانلودترین"}
    card_template = "question_bank/_card.html"

    def get_base_queryset(self):
        return public_question_list(self.request.user)


class SubjectQuestionListView(QuestionListView):
    def get_base_queryset(self):
        self.course = get_object_or_404(Course.objects.select_related("stage"), stage__slug=self.kwargs["stage_slug"], slug=self.kwargs["slug"], is_active=True)
        self.page_title = f"بانک سؤال {self.course.name} — {self.course.stage.name}"
        return super().get_base_queryset().filter(course=self.course)


class QuestionDetailView(ViewCountMixin, SeoMixin, DetailView):
    """/question-bank/questions/<pk>/ — آدرس بر اساس شناسهٔ عددی؛ دسترسی با visible_to کنترل می‌شود."""

    template_name = "question_bank/detail.html"
    context_object_name = "question"

    def get_queryset(self):
        return question_detail_queryset(self.request.user)

    def get(self, request, *args, **kwargs):
        self.object = self.get_object()
        self.count_view()
        return self.render_to_response(self.get_context_data(object=self.object))

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        q = self.object
        # پاسخ و گزینهٔ صحیح فقط برای کاربران واردشده (مزیت عضویت)
        files = q.file_attachments
        ctx["primary_attachment"] = next((a for a in files if a.is_primary), files[0] if files else None)
        ctx["show_answers"] = self.request.user.is_authenticated
        ctx["seo"] = self.get_seo(title=q.seo_title, description=q.summary[:160], canonical=self.request.build_absolute_uri(q.get_absolute_url()))
        return ctx
