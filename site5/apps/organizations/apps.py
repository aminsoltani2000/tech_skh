from django.apps import AppConfig


class OrganizationsConfig(AppConfig):
    name = "apps.organizations"
    verbose_name = "دبیرخانه‌ها و گروه‌های کیفیت‌بخشی"

    def ready(self):
        from . import signals  # noqa: F401
