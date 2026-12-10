from django.apps import AppConfig


class CertificatesConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.certificates"
    verbose_name = "گواهی‌ها و تقدیرنامه‌ها"

    def ready(self):
        # تیک «گواهی و تقدیرنامه» در فرم کاربر (مدیر به هر همکار می‌دهد؛ مدیر سایت همیشه دسترسی دارد)
        from apps.dashboard.registry import register_extra_perm

        register_extra_perm("certificates", "گواهی و تقدیرنامه")
