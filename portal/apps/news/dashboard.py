from apps.core.forms import AttachmentFormSet
from apps.dashboard.registry import Module, register

from .forms import NewsForm
from .models import News

register(Module(
    key="news", model=News, title="اخبار", form_class=NewsForm, formsets=[("attachments", AttachmentFormSet)],
    search_fields=("title", "summary"), select_related=("category",),
))
