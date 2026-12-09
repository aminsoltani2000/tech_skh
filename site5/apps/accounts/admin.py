from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin

from .models import User


@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    list_display = ("username", "get_full_name", "phone", "role", "is_active", "last_login")
    list_filter = ("role", "is_active")
    search_fields = ("username", "first_name", "last_name", "email", "phone")
    fieldsets = DjangoUserAdmin.fieldsets + (("نقش و اطلاعات تکمیلی", {"fields": ("role", "phone", "avatar")}),)
    add_fieldsets = DjangoUserAdmin.add_fieldsets + (
        ("نقش و اطلاعات تکمیلی", {"fields": ("role", "phone")}),
    )

    def get_fieldsets(self, request, obj=None):
        fieldsets = super().get_fieldsets(request, obj)
        if obj is None:
            return fieldsets
        # is_staff / is_superuser از روی «نقش» همگام می‌شوند؛ ویرایش دستی‌شان بی‌معناست.
        cleaned = []
        for name, opts in fieldsets:
            fields = tuple(f for f in opts.get("fields", ()) if f not in ("is_staff", "is_superuser"))
            cleaned.append((name, {**opts, "fields": fields}))
        return cleaned

    def get_readonly_fields(self, request, obj=None):
        ro = list(super().get_readonly_fields(request, obj))
        # فقط مدیر می‌تواند نقش‌ها را تغییر دهد (جلوگیری از ارتقای دسترسی)
        if not request.user.is_superuser:
            ro.append("role")
        return ro
