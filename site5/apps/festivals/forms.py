from django import forms
from django.forms import inlineformset_factory

from apps.core.forms import PublicFilterForm, RoleAwareModelForm, UnitFilterMixin

from .models import Festival, FestivalPhase, FestivalResult, FestivalType


class FestivalFilterForm(UnitFilterMixin, PublicFilterForm):
    festival_type = forms.ChoiceField(choices=[("", "همهٔ انواع"), *FestivalType.choices], required=False)
    year = forms.IntegerField(required=False, min_value=1300, max_value=1600)
    phase = forms.ChoiceField(choices=[("", "همهٔ وضعیت‌ها"), *FestivalPhase.choices], required=False)


class FestivalForm(RoleAwareModelForm):
    class Meta:
        model = Festival
        fields = [
            "title", "subtitle", "slug", "summary", "body", "cover_image", "cover_alt", "festival_type", "academic_year",
            "organizer", "audience", "starts_on", "submission_deadline", "ends_on", "registration_url", "stages",
            "author", "tags", "organizations", "groups", "is_featured",
            "status", "visibility", "published_at", "meta_title", "meta_description",
        ]


ResultFormSet = inlineformset_factory(
    Festival, FestivalResult, fields=("title", "body", "is_published", "order"), extra=1, can_delete=True
)
