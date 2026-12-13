from django.core.exceptions import ValidationError

from apps.core.forms import AttachmentFormSet
from apps.dashboard.registry import Module, register

from .forms import QuestionForm
from .models import Question


def require_file(form, formsets):
    """هر مورد باید حداقل یک فایل (یا لینک) نمونه سؤال داشته باشد."""
    live = [
        f for f in formsets["attachments"].forms
        if f.cleaned_data and not f.cleaned_data.get("DELETE") and (f.cleaned_data.get("file") or f.cleaned_data.get("external_url"))
    ]
    if not live:
        raise ValidationError("حداقل یک فایل نمونه سؤال (مثلاً PDF) پیوست کنید.")


register(Module(
    key="question-bank", model=Question, title="بانک سؤالات", form_class=QuestionForm,
    formsets=[("attachments", AttachmentFormSet)],
    search_fields=("title", "summary", "source"), select_related=("course__stage",), extra_validation=require_file,
))
