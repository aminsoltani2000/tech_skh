from django import forms

from apps.core.forms import PublicFilterForm, RoleAwareModelForm, UnitFilterMixin
from apps.curriculum.models import Course, Grade, Stage, StudyField

from .models import EducationalContent, ResourceKind


class ContentFilterForm(UnitFilterMixin, PublicFilterForm):
    stage = forms.ModelChoiceField(Stage.objects.filter(is_active=True), to_field_name="slug", required=False, empty_label="همهٔ مقاطع")
    course = forms.ModelChoiceField(Course.objects.filter(is_active=True).select_related("stage"), required=False, empty_label="همهٔ دروس")
    grade = forms.ModelChoiceField(Grade.objects.select_related("stage"), required=False, empty_label="همهٔ پایه‌ها")
    study_field = forms.ModelChoiceField(StudyField.objects.filter(is_active=True), to_field_name="slug", required=False, empty_label="همهٔ رشته‌ها")
    resource_kind = forms.ChoiceField(choices=[("", "همهٔ انواع"), *ResourceKind.choices], required=False)


class ContentForm(RoleAwareModelForm):
    class Meta:
        model = EducationalContent
        fields = [
            "title", "subtitle", "slug", "summary", "body", "cover_image", "cover_alt", "resource_kind",
            "course", "grade", "study_field", "chapter", "topic", "author", "tags", "organizations", "groups",
            "is_featured", "status", "visibility", "published_at", "meta_title", "meta_description",
        ]
