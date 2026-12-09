from django.apps import AppConfig
from django.utils.module_loading import autodiscover_modules


class DashboardConfig(AppConfig):
    name = "apps.dashboard"
    verbose_name = "داشبورد مدیریت محتوا"

    def ready(self):
        autodiscover_modules("dashboard")  # هر اپ با فایل dashboard.py خودش را ثبت می‌کند
        from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed

        from . import signals

        user_logged_in.connect(signals.on_login, dispatch_uid="dash_login")
        user_login_failed.connect(signals.on_login_failed, dispatch_uid="dash_login_failed")
        user_logged_out.connect(signals.on_logout, dispatch_uid="dash_logout")
