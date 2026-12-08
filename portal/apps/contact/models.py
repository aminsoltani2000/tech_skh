from django.conf import settings
from django.db import models

from apps.core.models import TimeStampedModel


class MessageStatus(models.TextChoices):
    NEW = "new", "جدید"
    READ = "read", "خوانده‌شده"
    REPLIED = "replied", "پاسخ داده شد"
    SPAM = "spam", "هرزنامه"


class ContactMessage(TimeStampedModel):
    """پیام‌های فرم «ارتباط با ما». فقط ایجاد از سمت بازدیدکننده؛ مدیریت از ادمین."""

    full_name = models.CharField("نام و نام خانوادگی", max_length=150)
    email = models.EmailField("ایمیل", blank=True)
    phone = models.CharField("تلفن", max_length=20, blank=True)
    subject = models.CharField("موضوع", max_length=200)
    message = models.TextField("پیام", max_length=5000)

    status = models.CharField("وضعیت", max_length=8, choices=MessageStatus.choices, default=MessageStatus.NEW, db_index=True)
    handled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name="رسیدگی‌کننده", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="handled_messages",
    )
    internal_note = models.TextField("یادداشت داخلی", blank=True)

    ip_address = models.GenericIPAddressField("آی‌پی", null=True, blank=True, editable=False)
    user_agent = models.CharField("مرورگر", max_length=300, blank=True, editable=False)

    class Meta:
        verbose_name = "پیام تماس"
        verbose_name_plural = "پیام‌های تماس"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.full_name} — {self.subject}"
