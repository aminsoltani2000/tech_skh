from django import forms

from apps.core.forms import PublicFilterForm, RoleAwareModelForm
from apps.curriculum.models import Course, Grade, Stage, StudyField

from .models import Question


class QuestionFilterForm(PublicFilterForm):
    stage = forms.ModelChoiceField(Stage.objects.filter(is_active=True), to_field_name="slug", required=False, empty_label="همهٔ مقاطع")
    course = forms.ModelChoiceField(Course.objects.filter(is_active=True).select_related("stage"), required=False, empty_label="همهٔ دروس")
    grade = forms.ModelChoiceField(Grade.objects.select_related("stage"), required=False, empty_label="همهٔ پایه‌ها")
    study_field = forms.ModelChoiceField(StudyField.objects.filter(is_active=True), to_field_name="slug", required=False, empty_label="همهٔ رشته‌ها")


class QuestionForm(RoleAwareModelForm):
    class Meta:
        model = Question
        fields = [
            "title", "summary", "course", "grade", "study_field", "chapter", "topic", "source", "academic_year",
            "author", "tags", "organizations", "groups", "status", "visibility", "published_at",
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["title"].widget.attrs.update(placeholder="مثال: نمونه سؤال شیمی یازدهم تجربی فصل ۱ و ۲ و ۳")
        self.fields["summary"].widget.attrs.update(rows=4)
        self.fields["summary"].required = True

