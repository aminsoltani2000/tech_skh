from apps.accounts.models import Role
from apps.core.forms import ContactChannelFormSet
from apps.dashboard.registry import Module, register

from .forms import OrganizationForm, SectionFormSet
from .models import Organization

register(Module(
    key="organizations", model=Organization, title="دبیرخانه‌ها و گروه‌های کیفیت‌بخشی", form_class=OrganizationForm,
    formsets=[("sections", SectionFormSet), ("contacts", ContactChannelFormSet)], search_fields=("name", "specialty"),
    scope="admin", visible_roles=(Role.ADMIN,), create_roles=(Role.ADMIN,),
))
