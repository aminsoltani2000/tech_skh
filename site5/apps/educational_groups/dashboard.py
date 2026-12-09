from apps.accounts.models import Role
from apps.core.forms import ContactChannelFormSet
from apps.dashboard.registry import Module, register

from .forms import GroupForm, GroupHeadForm, MemberFormSet
from .models import Group

register(Module(
    key="educational-groups", model=Group, title="گروه‌های درسی", form_class=GroupForm, limited_form_class=GroupHeadForm,
    formsets=[("members", MemberFormSet), ("contacts", ContactChannelFormSet)],
    limited_formsets=[("contacts", ContactChannelFormSet)], search_fields=("name", "summary"),
    select_related=("stage",), scope="group",
    visible_roles=(Role.ADMIN, Role.GROUP_HEAD), create_roles=(Role.ADMIN,),
))
