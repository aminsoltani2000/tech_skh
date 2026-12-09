import os

from django.conf import settings
from django.db import models


class SmsSettings(models.Model):
    """
    تنظیمات پیامک sms.ir (یک ردیف یکتا؛ مدیر از «داشبورد ‹ پیامک» ویرایش می‌کند).

    کلید API اگر در محیط (SMSIR_API_KEY در .env) تعریف شده باشد بر مقدار پایگاه داده برتری دارد؛
    این امن‌ترین حالت است چون کلید هرگز در دیتابیس و پشتیبان‌ها نمی‌ماند.
    """

    enabled = models.BooleanField("ورود با پیامک فعال باشد", default=False)
    allow_staff_roles = models.BooleanField(
        "ورود پیامکی برای همکاران پنل که گذرواژه هم دارند، مجاز باشد", default=False
    )
    api_key = models.CharField("کلید API", max_length=200, blank=True)
    template_id = models.PositiveIntegerField("شمارهٔ قالب (TemplateId)", null=True, blank=True)
    code_param = models.CharField("نام پارامتر کد در قالب", max_length=40, default="Code")
    updated_at = models.DateTimeField("آخرین تغییر", auto_now=True)

    class Meta:
        verbose_name = "تنظیمات پیامک"
        verbose_name_plural = "تنظیمات پیامک"

    def __str__(self):
        return "تنظیمات پیامک"

    def save(self, *args, **kwargs):
        self.pk = 1  # تک‌ردیفی
        super().save(*args, **kwargs)

    @classmethod
    def load(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    @property
    def effective_api_key(self):
        return (getattr(settings, "SMSIR_API_KEY", "") or os.environ.get("SMSIR_API_KEY", "") or self.api_key or "").strip()

    @property
    def key_from_env(self):
        return bool(getattr(settings, "SMSIR_API_KEY", ""))

    @property
    def is_configured(self):
        return bool(self.effective_api_key and self.template_id)

    @property
    def is_ready(self):
        """ورود با پیامک روشن و کامل تنظیم‌شده است."""
        return self.enabled and self.is_configured

    @property
    def masked_key(self):
        key = self.effective_api_key
        return f"••••••••{key[-4:]}" if len(key) > 8 else ("••••" if key else "")


class LoginCode(models.Model):
    """کد یک‌بارمصرف ورود. خود کد ذخیره نمی‌شود؛ فقط HMAC آن (با SECRET_KEY)."""

    phone = models.CharField("شمارهٔ همراه", max_length=11, db_index=True)
    code_hash = models.CharField("هش کد", max_length=64)
    created_at = models.DateTimeField("ساخته‌شده", auto_now_add=True)
    expires_at = models.DateTimeField("انقضا")
    attempts = models.PositiveSmallIntegerField("تلاش‌های نادرست", default=0)
    consumed = models.BooleanField("مصرف‌شده", default=False)

    class Meta:
        verbose_name = "کد ورود"
        verbose_name_plural = "کدهای ورود"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.phone[:4]}***{self.phone[-2:]} @ {self.created_at:%Y-%m-%d %H:%M}"
