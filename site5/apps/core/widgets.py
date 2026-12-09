"""ویجت‌های فرم: ویرایشگر متن غنی و انتخابگر تاریخ شمسی غلتکی.

هر دو «ارتقای تدریجی»اند: بدون JS همان textarea / ورودی date مرورگر کار می‌کند و مقدار ارسالی به سرور
در هر دو حالت یکسان است (HTML برای متن، تاریخ میلادی ISO برای تاریخ‌ها).
"""
from django import forms
from django.forms.widgets import Script


class RichTextWidget(forms.Textarea):
    """<textarea data-rte> که static/js/rte.js آن را به ویرایشگر راست‌به‌چپ تبدیل می‌کند."""

    def __init__(self, attrs=None):
        base = {"data-rte": "1", "rows": 12}
        base.update(attrs or {})
        super().__init__(base)

    def get_context(self, name, value, attrs):
        ctx = super().get_context(name, value, attrs)
        try:  # نشانی بارگذاری تصویر (فقط وقتی داشبورد نصب است)
            from django.urls import reverse

            ctx["widget"]["attrs"].setdefault("data-upload-url", reverse("dashboard:editor_upload"))
        except Exception:  # noqa: BLE001
            pass
        return ctx

    class Media:
        css = {"all": ["css/rte.css"]}
        js = [Script("js/rte.js", defer=True)]


class _JalaliMedia:
    class Media:
        css = {"all": ["css/jalali-picker.css"]}
        js = [Script("js/jalali-core.js", defer=True), Script("js/jalali-picker.js", defer=True)]


class JalaliDateInput(_JalaliMedia, forms.DateInput):
    """تاریخ: مقدار فرم YYYY-MM-DD (میلادی)؛ نمایش و انتخاب شمسی با چرخ."""

    def __init__(self, attrs=None, format="%Y-%m-%d"):
        base = {"type": "date", "data-jalali": "date"}
        base.update(attrs or {})
        super().__init__(attrs=base, format=format)


class JalaliDateTimeInput(_JalaliMedia, forms.DateTimeInput):
    """تاریخ و ساعت: مقدار فرم YYYY-MM-DDTHH:MM (به وقت محلی تهران)."""

    def __init__(self, attrs=None, format="%Y-%m-%dT%H:%M"):
        base = {"type": "datetime-local", "data-jalali": "datetime"}
        base.update(attrs or {})
        super().__init__(attrs=base, format=format)
