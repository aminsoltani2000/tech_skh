from django.contrib import admin

from apps.core.admin import AttachmentInline, PublishableAdmin

from .models import Question


@admin.register(Question)
class QuestionAdmin(PublishableAdmin):
    list_display = ("__str__", "course", "grade", "study_field", "view_count", "status", "visibility")
    list_filter = ("status", "visibility", "course__stage", "grade", "study_field")
    search_fields = ("title", "summary", "source", "course__name")
    autocomplete_fields = ("course", "chapter", "topic", "author", "tags", "organizations", "groups")
    inlines = [AttachmentInline]
    readonly_fields = ("view_count",)
    fieldsets = (
        ("نمونه سؤال", {"fields": ("title", "summary")}),
        ("جایگاه آموزشی", {"fields": ("course", "grade", "study_field", "chapter", "topic")}),
        ("مشخصات", {"fields": ("source", "academic_year", "author", "tags", "organizations", "groups")}),
        ("انتشار", {"fields": ("status", "visibility", "published_at")}),
        ("اطلاعات سیستمی", {"classes": ("collapse",), "fields": ("view_count", "created_by", "created_at", "updated_by", "updated_at")}),
    )
