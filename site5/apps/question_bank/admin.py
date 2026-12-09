from django import forms
from django.contrib import admin
from django.core.exceptions import ValidationError

from apps.core.admin import AttachmentInline, PublishableAdmin

from .models import OPTION_TYPES, Question, QuestionOption


class OptionFormSet(forms.BaseInlineFormSet):
    def clean(self):
        super().clean()
        qtype = self.data.get("question_type") or getattr(self.instance, "question_type", None)
        if qtype not in OPTION_TYPES:
            return
        forms_ = [f for f in self.forms if f.cleaned_data and not f.cleaned_data.get("DELETE")]
        if len(forms_) < 2:
            raise ValidationError("سؤال گزینه‌ای حداقل دو گزینه لازم دارد.")
        if sum(bool(f.cleaned_data.get("is_correct")) for f in forms_) != 1:
            raise ValidationError("دقیقاً یک گزینه باید صحیح باشد.")


class OptionInline(admin.TabularInline):
    model = QuestionOption
    formset = OptionFormSet
    extra = 4


@admin.register(Question)
class QuestionAdmin(PublishableAdmin):
    list_display = ("__str__", "course", "grade", "question_type", "difficulty", "status", "visibility")
    list_filter = ("status", "visibility", "question_type", "difficulty", "course__stage", "grade", "study_field")
    search_fields = ("text", "source", "course__name")
    autocomplete_fields = ("course", "chapter", "topic", "author", "tags", "organizations", "groups")
    inlines = [OptionInline, AttachmentInline]
    fieldsets = (
        ("سؤال", {"fields": ("text", "question_type", "difficulty", "score", "estimated_minutes", "answer")}),
        ("جایگاه آموزشی", {"fields": ("course", "grade", "study_field", "chapter", "topic")}),
        ("مشخصات", {"fields": ("source", "academic_year", "author", "tags", "organizations", "groups")}),
        ("انتشار", {"fields": ("status", "visibility", "published_at")}),
        ("اطلاعات سیستمی", {"classes": ("collapse",), "fields": ("created_by", "created_at", "updated_by", "updated_at")}),
    )
