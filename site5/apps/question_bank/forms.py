from django import forms
from django.forms import inlineformset_factory

from apps.core.forms import PublicFilterForm, RoleAwareModelForm
from apps.curriculum.models import Course, Grade, StudyField

from .models import Difficulty, Question, QuestionOption, QuestionType


class QuestionFilterForm(PublicFilterForm):
    course = forms.ModelChoiceField(Course.objects.filter(is_active=True).select_related("stage"), required=False, empty_label="همهٔ دروس")
    grade = forms.ModelChoiceField(Grade.objects.select_related("stage"), required=False, empty_label="همهٔ پایه‌ها")
    study_field = forms.ModelChoiceField(StudyField.objects.filter(is_active=True), to_field_name="slug", required=False, empty_label="همهٔ رشته‌ها")
    question_type = forms.ChoiceField(choices=[("", "همهٔ انواع"), *QuestionType.choices], required=False)
    difficulty = forms.ChoiceField(choices=[("", "همهٔ سطوح"), *Difficulty.choices], required=False)


class QuestionForm(RoleAwareModelForm):
    class Meta:
        model = Question
        fields = [
            "text", "question_type", "difficulty", "score", "estimated_minutes", "answer", "course", "grade",
            "study_field", "chapter", "topic", "source", "academic_year", "author", "tags", "organizations", "groups",
            "status", "visibility", "published_at",
        ]


OptionFormSet = inlineformset_factory(
    Question, QuestionOption, fields=("text", "image", "is_correct", "order"), extra=4, can_delete=True
)
