from apps.accounts.models import Role
from apps.dashboard.registry import Module, register

from .forms import StaticPageForm
from .models import StaticPage

register(Module(
    key="pages", model=StaticPage, title="صفحه‌های ثابت (درباره ما، ...)", form_class=StaticPageForm,
    search_fields=("title", "slug"), scope="admin", visible_roles=(Role.ADMIN,), create_roles=(Role.ADMIN,),
))
