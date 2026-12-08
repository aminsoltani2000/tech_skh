from apps.accounts.models import Role
from apps.core.forms import AttachmentFormSet
from apps.dashboard.registry import Module, register

from .forms import ReportForm
from .models import Report

register(Module(
    key="reports", model=Report, title="گزارش‌ها", form_class=ReportForm, formsets=[("attachments", AttachmentFormSet)],
    search_fields=("title", "summary"), select_related=("category",),
    visible_roles=(Role.ADMIN, Role.AUTHOR, Role.GROUP_HEAD), create_roles=(Role.ADMIN, Role.AUTHOR, Role.GROUP_HEAD),
))
