from django.contrib import admin

from apps.core.admin import ContentAdmin

from .models import News, NewsCategory


@admin.register(NewsCategory)
class NewsCategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "order", "is_active")
    search_fields = ("name",)


@admin.register(News)
class NewsAdmin(ContentAdmin):
    list_display = ("title", "category", "priority", "status", "visibility", "published_at", "is_pinned")
    list_filter = ("status", "visibility", "category", "priority", "is_pinned", "is_featured")
    autocomplete_fields = (*ContentAdmin.autocomplete_fields, "organizations", "groups")
    filter_horizontal = ("stages",)
    extra_fieldsets = (("ویژگی‌های خبر", {"fields": ("category", "priority", "is_pinned")}),)
