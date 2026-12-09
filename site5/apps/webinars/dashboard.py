from apps.accounts.models import Role
from apps.core.forms import AttachmentFormSet
from apps.dashboard.registry import Module, register

from .forms import ParticipantFormSet, WebinarForm
from .models import Webinar

register(Module(
    key="webinars", model=Webinar, title="وبینارها", form_class=WebinarForm,
    formsets=[("participants", ParticipantFormSet), ("attachments", AttachmentFormSet)],
    search_fields=("title", "summary"),
    visible_roles=(Role.ADMIN, Role.AUTHOR, Role.GROUP_HEAD), create_roles=(Role.ADMIN, Role.AUTHOR, Role.GROUP_HEAD),
))
