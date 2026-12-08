from django.contrib import admin

from apps.core.admin import ContentAdmin

from .models import EducationalContent


@admin.register(EducationalContent)
class EducationalContentAdmin(ContentAdmin):
    list_display = ("title", "resource_kind", "course", "grade", "status", "visibility", "published_at")
    list_filter = ("status", "visibility", "resource_kind", "course__stage", "grade", "study_field")
    search_fields = (*ContentAdmin.search_fields, "course__name")
    autocomplete_fields = (*ContentAdmin.autocomplete_fields, "course", "chapter", "topic", "organizations", "groups")
    extra_fieldsets = (
        ("جایگاه آموزشی", {"fields": ("resource_kind", "course", "grade", "study_field", "chapter", "topic")}),
    )
