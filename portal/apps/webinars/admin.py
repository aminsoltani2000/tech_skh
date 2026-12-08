from django.contrib import admin

from apps.core.admin import ContentAdmin

from .models import Webinar, WebinarParticipant


class ParticipantInline(admin.TabularInline):
    model = WebinarParticipant
    extra = 0
    autocomplete_fields = ("person",)


@admin.register(Webinar)
class WebinarAdmin(ContentAdmin):
    list_display = ("title", "starts_at", "ends_at", "execution_level", "is_canceled", "status", "visibility")
    list_filter = ("status", "visibility", "is_canceled", "execution_level", "is_featured")
    date_hierarchy = "starts_at"
    autocomplete_fields = (*ContentAdmin.autocomplete_fields, "organizations", "groups")
    filter_horizontal = ("stages",)
    inlines = [ParticipantInline, *ContentAdmin.inlines]
    extra_fieldsets = (
        ("برگزاری", {"fields": ("starts_at", "ends_at", "execution_level", "audience", "capacity")}),
        ("لینک‌ها", {"fields": ("registration_url", "join_url")}),
        ("لغو", {"fields": ("is_canceled", "cancel_reason")}),
    )
