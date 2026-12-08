from django import forms
from django.forms import inlineformset_factory

from apps.core.forms import PublicFilterForm, RoleAwareModelForm

from .models import Organization, OrganizationSection


class OrganizationFilterForm(PublicFilterForm):
    pass


class OrganizationForm(RoleAwareModelForm):
    class Meta:
        model = Organization
        fields = ["name", "kind", "slug", "image", "summary", "description", "specialty", "system_url", "order",
                  "status", "visibility", "published_at"]


SectionFormSet = inlineformset_factory(
    Organization, OrganizationSection, fields=("section_type", "custom_title", "is_enabled", "items_limit", "order"),
    extra=0, can_delete=False,
)
