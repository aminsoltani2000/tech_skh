from django import forms
from django.contrib.contenttypes.forms import BaseGenericInlineFormSet  # noqa: F401
from django.forms import inlineformset_factory

from apps.core.forms import PublicFilterForm, RoleAwareModelForm, UnitFilterMixin
from apps.curriculum.models import Stage

from .models import ExecutionLevel, Webinar, WebinarParticipant, WebinarPhase


class WebinarFilterForm(UnitFilterMixin, PublicFilterForm):
    phase = forms.ChoiceField(choices=[("", "همهٔ وضعیت‌ها"), *WebinarPhase.choices], required=False)
    stage = forms.ModelChoiceField(Stage.objects.filter(is_active=True), to_field_name="slug", required=False, empty_label="همهٔ مقاطع")
    level = forms.ChoiceField(choices=[("", "همهٔ سطوح"), *ExecutionLevel.choices], required=False)


class WebinarForm(RoleAwareModelForm):
    class Meta:
        model = Webinar
        fields = [
            "title", "subtitle", "slug", "summary", "body", "cover_image", "cover_alt", "starts_at", "ends_at",
            "execution_level", "audience", "capacity", "registration_url", "join_url", "is_canceled", "cancel_reason",
            "stages", "author", "tags", "organizations", "groups", "is_featured",
            "status", "visibility", "published_at", "meta_title", "meta_description",
        ]


ParticipantFormSet = inlineformset_factory(
    Webinar, WebinarParticipant, fields=("person", "role", "order"), extra=2, can_delete=True
)
