from apps.core.forms import AttachmentFormSet
from apps.dashboard.registry import Module, register

from .forms import FestivalForm, ResultFormSet
from .models import Festival

register(Module(
    key="festivals", model=Festival, title="جشنواره‌ها و فراخوان‌ها", form_class=FestivalForm,
    formsets=[("attachments", AttachmentFormSet), ("results", ResultFormSet)], search_fields=("title", "summary"),
))
