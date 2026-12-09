from django import forms

from apps.core.forms import PublicFilterForm, RoleAwareModelForm, UnitFilterMixin
from apps.curriculum.models import Course, Stage

from .models import ResourceCategory, ResourceType, TeacherResource


class ResourceFilterForm(UnitFilterMixin, PublicFilterForm):
    category = forms.ModelChoiceField(
        ResourceCategory.objects.filter(is_active=True), to_field_name="slug", required=False, empty_label="همه دسته‌ها"
    )
    resource_type = forms.ChoiceField(choices=[("", "همهٔ انواع"), *ResourceType.choices], required=False)
    stage = forms.ModelChoiceField(Stage.objects.filter(is_active=True), to_field_name="slug", required=False, empty_label="همهٔ مقاطع")
    course = forms.ModelChoiceField(
        Course.objects.filter(is_active=True).select_related("stage"), required=False, empty_label="همهٔ دروس"
    )


class ResourceForm(RoleAwareModelForm):
    class Meta:
        model = TeacherResource
        fields = [
            "title", "subtitle", "slug", "summary", "body", "cover_image", "cover_alt", "category", "resource_type",
            "stages", "grades", "courses", "author", "tags", "organizations", "groups", "is_featured",
            "status", "visibility", "published_at", "meta_title", "meta_description",
        ]
