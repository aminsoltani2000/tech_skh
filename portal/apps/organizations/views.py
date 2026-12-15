from django.utils.decorators import method_decorator
from django.views.generic import TemplateView

from apps.core.cache import public_cache
from apps.core.views.public import PublicDetailView, PublicListView, SeoMixin

from .forms import OrganizationFilterForm
from .models import OrganizationKind
from .selectors import organization_detail_queryset, public_organizations, section_items


@method_decorator(public_cache(300, params=()), name="dispatch")
class OrganizationIndexView(SeoMixin, TemplateView):
    """/organizations/ — مدخل: دبیرخانه‌ها + گروه‌های کیفیت‌بخشی (هر کدام حداکثر ۹ مورد)."""

    template_name = "organizations/index.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        user = self.request.user
        ctx["secretariats"] = list(public_organizations(user, OrganizationKind.SECRETARIAT)[:9])
        ctx["quality_groups"] = list(public_organizations(user, OrganizationKind.QUALITY_GROUP)[:9])
        ctx["seo"] = self.get_seo(title="دبیرخانه‌ها و گروه‌ها", canonical=self.request.build_absolute_uri(self.request.path))
        return ctx


class _OrganizationList(PublicListView):
    pagination_key = "organizations"
    filter_form_class = OrganizationFilterForm
    search_fields = ("name", "specialty", "summary")
    sort_options = {"newest": ("order", "name", "id")}
    sort_labels = {"newest": "پیش‌فرض"}
    template_name = "organizations/list.html"
    kind = None

    def get_base_queryset(self):
        return public_organizations(self.request.user, self.kind)


@method_decorator(public_cache(300), name="dispatch")
class SecretariatListView(_OrganizationList):
    kind = OrganizationKind.SECRETARIAT
    page_title = "دبیرخانه‌های کشوری"


@method_decorator(public_cache(300), name="dispatch")
class QualityGroupListView(_OrganizationList):
    kind = OrganizationKind.QUALITY_GROUP
    page_title = "گروه‌های کیفیت‌بخشی"


class _OrganizationDetail(PublicDetailView):
    template_name = "organizations/detail.html"
    kind = None

    def get_queryset(self):
        return organization_detail_queryset(self.request.user, self.kind)

    def get_related(self, obj):
        user = self.request.user
        sections = [{"section": s, "items": section_items(obj, s, user)} for s in obj.enabled_sections]
        return {"sections": sections}


class SecretariatDetailView(_OrganizationDetail):
    kind = OrganizationKind.SECRETARIAT


class QualityGroupDetailView(_OrganizationDetail):
    kind = OrganizationKind.QUALITY_GROUP
