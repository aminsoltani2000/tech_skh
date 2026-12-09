from django.db import models

from .sanitizer import sanitize_html
from .widgets import RichTextWidget


class RichTextField(models.TextField):
    """
    متن HTML غنی که پیش از هر ذخیره‌سازی (admin، shell، bulk_create و ...) پاک‌سازی می‌شود.
    در فرم‌های داشبورد با ویرایشگر راست‌به‌چپ (static/js/rte.js) نمایش داده می‌شود؛ امنیت به ویرایشگر
    وابسته نیست و سرور همیشه خودش پاک‌سازی می‌کند.
    """

    def formfield(self, **kwargs):
        # در پنل Django Admin ویجت خود ادمین جایگزین می‌شود (kwargs پر است)؛ در داشبورد ویرایشگر غنی.
        kwargs.setdefault("widget", RichTextWidget)
        return super().formfield(**kwargs)

    def pre_save(self, model_instance, add):
        value = super().pre_save(model_instance, add)
        if value:
            value = sanitize_html(value)
            setattr(model_instance, self.attname, value)
        return value
