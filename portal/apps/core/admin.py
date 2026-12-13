"""کلاس‌های پایهٔ ادمین؛ همهٔ ماژول‌ها از این‌ها ارث می‌برند تا پنل مدیریت یکدست بماند."""
from django.contrib import admin
from django.contrib.contenttypes.admin import GenericTabularInline
from django.utils import timezone

from .models import (
    AcademicYear, Attachment, Banner, ContactChannel, Menu, MenuItem, PublishStatus, RelatedSystem, StaticPage, Tag,
)


class AttachmentInline(GenericTabularInline):
    model = Attachment
    extra = 0
    fields = ("kind", "role", "title", "file", "external_url", "is_primary", "is_public", "order")


class ContactChannelInline(GenericTabularInline):
    model = ContactChannel
    extra = 0
    fields = ("channel_type", "value", "label", "is_public", "order")


class UserStampedAdminMixin:
    """created_by / updated_by را از request.user پر می‌کند."""

    def save_model(self, request, obj, form, change):
        if not change and hasattr(obj, "created_by_id"):
            obj.created_by = request.user
        if hasattr(obj, "updated_by_id"):
            obj.updated_by = request.user
        super().save_model(request, obj, form, change)


@admin.action(description="انتشار موارد انتخاب‌شده")
def make_published(modeladmin, request, queryset):
    now = timezone.now()
    queryset.filter(published_at__isnull=True).update(published_at=now)
    n = queryset.update(status=PublishStatus.PUBLISHED, updated_by=request.user)
    modeladmin.message_user(request, f"{n} مورد منتشر شد.")


@admin.action(description="بازگرداندن به پیش‌نویس")
def make_draft(modeladmin, request, queryset):
    n = queryset.update(status=PublishStatus.DRAFT, updated_by=request.user)
    modeladmin.message_user(request, f"{n} مورد به پیش‌نویس برگشت.")


@admin.action(description="بایگانی موارد انتخاب‌شده")
def make_archived(modeladmin, request, queryset):
    n = queryset.update(status=PublishStatus.ARCHIVED, updated_by=request.user)
    modeladmin.message_user(request, f"{n} مورد بایگانی شد.")


class PublishableAdmin(UserStampedAdminMixin, admin.ModelAdmin):
    list_filter = ("status", "visibility")
    actions = (make_published, make_draft, make_archived)
    list_per_page = 30
    save_on_top = True

    def get_readonly_fields(self, request, obj=None):
        return (*super().get_readonly_fields(request, obj), "created_at", "updated_at", "created_by", "updated_by")


class ContentAdmin(PublishableAdmin):
    """ادمین پایه برای هر مدلی که از ContentBase ارث می‌برد. فیلدهای اختصاصی را در extra_fieldsets بدهید."""

    list_display = ("title", "status", "visibility", "author", "published_at", "is_featured", "view_count")
    list_filter = ("status", "visibility", "is_featured")
    search_fields = ("title", "subtitle", "summary", "slug")
    date_hierarchy = "published_at"
    autocomplete_fields = ("author", "tags")
    inlines = [AttachmentInline]
    extra_fieldsets = ()  # فیلدهای اختصاصی هر ماژول
    link_fields = ("organizations", "groups", "stages")

    def get_readonly_fields(self, request, obj=None):
        return (*super().get_readonly_fields(request, obj), "view_count")

    def get_fieldsets(self, request, obj=None):
        names = {f.name for f in self.model._meta.get_fields()}
        links = tuple(f for f in self.link_fields if f in names)
        fieldsets = [
            (None, {"fields": ("title", "subtitle", "slug", "summary", "body", "cover_image", "cover_alt")}),
            ("انتشار", {"fields": ("status", "visibility", "published_at", "is_featured", "author", "tags")}),
        ]
        fieldsets += list(self.extra_fieldsets)
        if links:
            fieldsets.append(("ارتباط با گروه‌ها و مقاطع", {"fields": links}))
        fieldsets += [
            ("سئو", {"classes": ("collapse",), "fields": ("meta_title", "meta_description")}),
            ("اطلاعات سیستمی", {
                "classes": ("collapse",),
                "fields": ("view_count", "created_by", "created_at", "updated_by", "updated_at"),
            }),
        ]
        return fieldsets


@admin.register(Tag)
class TagAdmin(admin.ModelAdmin):
    list_display = ("name", "slug")
    search_fields = ("name",)


@admin.register(AcademicYear)
class AcademicYearAdmin(admin.ModelAdmin):
    list_display = ("__str__", "is_current")
    search_fields = ("start_year",)


class MenuItemInline(admin.TabularInline):
    model = MenuItem
    extra = 0
    fields = ("title", "url", "parent", "order", "separator_before", "open_in_new_tab", "visibility", "is_active")


@admin.register(Menu)
class MenuAdmin(admin.ModelAdmin):
    list_display = ("name", "key")
    inlines = [MenuItemInline]


@admin.register(Banner)
class BannerAdmin(admin.ModelAdmin):
    list_display = ("title", "placement", "order", "is_active", "starts_at", "ends_at")
    list_filter = ("placement", "is_active")
    search_fields = ("title",)


@admin.register(RelatedSystem)
class RelatedSystemAdmin(admin.ModelAdmin):
    list_display = ("title", "url", "is_external", "visibility", "order", "is_active")
    list_filter = ("is_external", "is_active", "visibility")
    search_fields = ("title", "description")


@admin.register(StaticPage)
class StaticPageAdmin(PublishableAdmin):
    list_display = ("title", "slug", "status", "visibility", "updated_at")
    search_fields = ("title", "slug", "lead")
    fieldsets = (
        (None, {"fields": ("title", "slug", "lead", "body")}),
        ("انتشار", {"fields": ("status", "visibility", "published_at")}),
        ("سئو", {"classes": ("collapse",), "fields": ("meta_description",)}),
    )
