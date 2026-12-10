from django.contrib import admin

from .models import CertTemplate, Signer


@admin.register(Signer)
class SignerAdmin(admin.ModelAdmin):
    list_display = ("name", "title", "is_active", "created_at")
    list_filter = ("is_active",)


@admin.register(CertTemplate)
class CertTemplateAdmin(admin.ModelAdmin):
    list_display = ("title", "kind", "is_active", "version", "updated_at")
    list_filter = ("kind", "is_active")
    exclude = ("design",)

