from django import forms
from django.forms import inlineformset_factory

from apps.core.forms import PublicFilterForm, RoleAwareModelForm
from apps.curriculum.models import Stage

from .models import Group, GroupMember


class GroupFilterForm(PublicFilterForm):
    stage = forms.ModelChoiceField(Stage.objects.filter(is_active=True), to_field_name="slug", required=False, empty_label="همهٔ مقاطع")
    active = forms.ChoiceField(choices=[("", "همه"), ("1", "فعال"), ("0", "غیرفعال")], required=False)


class GroupForm(RoleAwareModelForm):
    """فرم کامل (مدیر)."""

    class Meta:
        model = Group
        fields = ["name", "stage", "course", "slug", "image", "summary", "description", "is_active", "order",
                  "status", "visibility", "published_at"]


class GroupHeadForm(RoleAwareModelForm):
    """فرم محدود سرگروه: فقط معرفی گروه؛ نه نام/اسلاگ/وضعیت انتشار."""

    class Meta:
        model = Group
        fields = ["image", "summary", "description"]


MemberFormSet = inlineformset_factory(
    Group, GroupMember, fields=("person", "role", "position", "order", "joined_on", "is_active"), extra=1, can_delete=True
)
