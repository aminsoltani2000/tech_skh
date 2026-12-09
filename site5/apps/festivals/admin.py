from django.contrib import admin

from apps.core.admin import AttachmentInline, ContentAdmin

from .models import Festival, FestivalResult


class ResultInline(admin.StackedInline):
    model = FestivalResult
    extra = 0
    fields = ("title", "body", "is_published", "order")
    show_change_link = True


@admin.register(Festival)
class FestivalAdmin(ContentAdmin):
    list_display = ("title", "festival_type", "academic_year", "submission_deadline", "status", "visibility")
    list_filter = ("status", "visibility", "festival_type", "academic_year", "is_featured")
    autocomplete_fields = (*ContentAdmin.autocomplete_fields, "organizations", "groups")
    filter_horizontal = ("stages",)
    inlines = [*ContentAdmin.inlines, ResultInline]
    extra_fieldsets = (
        ("مشخصات", {"fields": ("festival_type", "academic_year", "organizer", "audience")}),
        ("زمان‌بندی و ثبت‌نام", {"fields": ("starts_on", "submission_deadline", "ends_on", "registration_url")}),
    )


@admin.register(FestivalResult)
class FestivalResultAdmin(admin.ModelAdmin):
    list_display = ("title", "festival", "is_published", "published_at")
    list_filter = ("is_published",)
    search_fields = ("title", "festival__title")
    autocomplete_fields = ("festival",)
    inlines = [AttachmentInline]
