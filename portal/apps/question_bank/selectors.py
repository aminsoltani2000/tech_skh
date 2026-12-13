from django.db.models import Prefetch

from apps.core.selectors import public_attachments_prefetch, with_download_total

from .models import Question, QuestionOption


def public_question_list(user):
    qs = (
        Question.objects.visible_to(user).select_related("course__stage", "grade", "study_field")
        .defer("answer", "text").prefetch_related(public_attachments_prefetch())
    )
    return with_download_total(qs)


def question_detail_queryset(user):
    return with_download_total(
        Question.objects.visible_to(user)
        .select_related("course__stage", "grade", "study_field", "chapter", "topic", "author", "academic_year")
        .prefetch_related(
            Prefetch("options", queryset=QuestionOption.objects.order_by("order", "id"), to_attr="option_list"),
            "tags", public_attachments_prefetch(),
        )
    )
