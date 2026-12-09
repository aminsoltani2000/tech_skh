from django.apps import AppConfig


class CoreConfig(AppConfig):
    name = "apps.core"
    verbose_name = "هستهٔ سامانه"

    def ready(self):
        from django.urls import register_converter

        from . import signals  # noqa: F401
        from .converters import UnicodeSlugConverter

        register_converter(UnicodeSlugConverter, "uslug")  # برای اسلاگ‌های قدیمی/یونیکد (اختیاری)
        signals.connect_cache_invalidation()
        signals.connect_file_cleanup()
