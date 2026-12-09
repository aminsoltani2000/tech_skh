from django.contrib import admin

from apps.core.admin import ContentAdmin

from .models import Report, ReportCategory


@admin.register(ReportCategory)
class ReportCategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "parent", "order", "is_active")
    search_fields = ("name",)


@admin.register(Report)
class ReportAdmin(ContentAdmin):
    list_display = ("title", "category", "academic_year", "report_date", "status", "visibility")
    list_filter = ("status", "visibility", "category", "academic_year")
    autocomplete_fields = (*ContentAdmin.autocomplete_fields, "organizations", "groups")
    extra_fieldsets = (("مشخصات گزارش", {"fields": ("category", "academic_year", "report_date")}),)
