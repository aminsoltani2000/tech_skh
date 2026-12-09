from django.core.exceptions import ValidationError

from apps.accounts.models import Role
from apps.core.forms import AttachmentFormSet
from apps.dashboard.registry import Module, register

from .forms import OptionFormSet, QuestionForm
from .models import OPTION_TYPES, Question


def validate_options(form, formsets):
    """سؤال گزینه‌ای: حداقل دو گزینه و دقیقاً یک گزینهٔ صحیح."""
    if form.cleaned_data.get("question_type") not in OPTION_TYPES:
        return
    fs = formsets["options"]
    live = [f for f in fs.forms if f.cleaned_data and not f.cleaned_data.get("DELETE")]
    if len(live) < 2:
        raise ValidationError("سؤال گزینه‌ای حداقل دو گزینه لازم دارد.")
    if sum(bool(f.cleaned_data.get("is_correct")) for f in live) != 1:
        raise ValidationError("دقیقاً یک گزینه باید صحیح باشد.")


register(Module(
    key="question-bank", model=Question, title="بانک سؤالات", form_class=QuestionForm,
    formsets=[("options", OptionFormSet), ("attachments", AttachmentFormSet)],
    search_fields=("text", "source"), select_related=("course__stage",), extra_validation=validate_options,
    visible_roles=(Role.ADMIN, Role.AUTHOR, Role.GROUP_HEAD), create_roles=(Role.ADMIN, Role.AUTHOR, Role.GROUP_HEAD),
))
