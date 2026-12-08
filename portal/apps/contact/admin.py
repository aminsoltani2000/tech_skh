from django.contrib import admin

from .models import ContactMessage


@admin.register(ContactMessage)
class ContactMessageAdmin(admin.ModelAdmin):
    list_display = ("subject", "full_name", "status", "created_at", "handled_by")
    list_filter = ("status", "created_at")
    search_fields = ("full_name", "email", "phone", "subject", "message")
    readonly_fields = ("full_name", "email", "phone", "subject", "message", "ip_address", "user_agent", "created_at")
    fields = (*readonly_fields, "status", "handled_by", "internal_note")

    def has_add_permission(self, request):
        return False  # پیام فقط از فرم عمومی ثبت می‌شود

    def save_model(self, request, obj, form, change):
        if "status" in form.changed_data and not obj.handled_by:
            obj.handled_by = request.user
        super().save_model(request, obj, form, change)
