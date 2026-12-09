from django.contrib import admin

from apps.core.admin import ContactChannelInline, PublishableAdmin

from .models import Group, GroupMember


class GroupMemberInline(admin.TabularInline):
    model = GroupMember
    extra = 0
    autocomplete_fields = ("person",)


@admin.register(Group)
class GroupAdmin(PublishableAdmin):
    list_display = ("name", "stage", "course", "is_active", "status", "visibility", "order")
    list_filter = ("stage", "is_active", "status", "visibility")
    search_fields = ("name", "slug", "course__name")
    autocomplete_fields = ("course",)
    inlines = [GroupMemberInline, ContactChannelInline]


@admin.register(GroupMember)
class GroupMemberAdmin(admin.ModelAdmin):
    list_display = ("person", "group", "role", "is_active")
    list_filter = ("role", "is_active", "group__stage")
    search_fields = ("person__first_name", "person__last_name", "group__name")
    autocomplete_fields = ("person", "group")
