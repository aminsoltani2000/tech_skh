from apps.accounts.models import Role
from apps.core.forms import AttachmentFormSet
from apps.dashboard.registry import Module, register

from .forms import ContentForm
from .models import EducationalContent

register(Module(
    key="educational-content", model=EducationalContent, title="محتوای آموزشی درسی", form_class=ContentForm,
    formsets=[("attachments", AttachmentFormSet)], search_fields=("title", "summary"), select_related=("course__stage",),
    visible_roles=(Role.ADMIN, Role.AUTHOR, Role.GROUP_HEAD), create_roles=(Role.ADMIN, Role.AUTHOR, Role.GROUP_HEAD),
))
