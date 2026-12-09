from apps.core.forms import AttachmentFormSet
from apps.dashboard.registry import Module, register

from .forms import ResourceForm
from .models import TeacherResource

register(Module(
    key="teacher-resources", model=TeacherResource, title="آموزش معلمان", form_class=ResourceForm,
    formsets=[("attachments", AttachmentFormSet)], search_fields=("title", "summary"), select_related=("category",),
))
