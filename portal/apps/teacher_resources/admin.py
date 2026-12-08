from django.contrib import admin

from apps.core.admin import ContentAdmin

from .models import ResourceCategory, TeacherResource


@admin.register(ResourceCategory)
class ResourceCategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "parent", "order", "is_active")
    search_fields = ("name",)


@admin.register(TeacherResource)
class TeacherResourceAdmin(ContentAdmin):
    list_display = ("title", "resource_type", "category", "status", "visibility", "published_at")
    list_filter = ("status", "visibility", "resource_type", "category", "is_featured")
    autocomplete_fields = (*ContentAdmin.autocomplete_fields, "organizations", "groups", "courses")
    filter_horizontal = ("stages", "grades")
    extra_fieldsets = (("طبقه‌بندی", {"fields": ("category", "resource_type", "grades", "courses")}),)
