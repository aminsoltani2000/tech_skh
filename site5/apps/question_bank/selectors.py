from django.db.models import Prefetch

from apps.core.selectors import public_attachments_prefetch

from .models import Question, QuestionOption


def public_question_list(user):
    return (
        Question.objects.visible_to(user).select_related("course__stage", "grade", "chapter").defer("answer")
    )


def question_detail_queryset(user):
    return (
        Question.objects.visible_to(user)
        .select_related("course__stage", "grade", "study_field", "chapter", "topic", "author", "academic_year")
        .prefetch_related(
            Prefetch("options", queryset=QuestionOption.objects.order_by("order", "id"), to_attr="option_list"),
            "tags", public_attachments_prefetch(),
        )
    )
