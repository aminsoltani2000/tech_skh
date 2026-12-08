from django.contrib import admin

from apps.core.admin import ContactChannelInline, PublishableAdmin

from .models import Organization, OrganizationSection


class SectionInline(admin.TabularInline):
    model = OrganizationSection
    extra = 0


@admin.register(Organization)
class OrganizationAdmin(PublishableAdmin):
    list_display = ("name", "kind", "status", "visibility", "order")
    list_filter = ("kind", "status", "visibility")
    search_fields = ("name", "specialty", "slug")
    inlines = [SectionInline, ContactChannelInline]
