"""
آمار ترافیک سایت (سبک و بدون وابستگی خارجی).

* DailyTraffic    : بازدید صفحه و بازدیدکنندهٔ یکتا برای هر روز.
* DailyVisitor    : شناسهٔ ناشناس (هش نمکی روزانه از آی‌پی + مرورگر) فقط برای شمردن «یکتا». پس از ۲ روز پاک می‌شود.
* PageHitDaily    : تعداد بازدید هر نشانی (path) در هر روز، برای «پربازدیدترین صفحه‌ها».

آی‌پی یا مرورگر خام هرگز ذخیره نمی‌شود. بازدید «محتوا» (خبر، وبینار، ...) جداگانه در core.ViewDaily نگهداری می‌شود.
"""
from django.conf import settings
from django.db import models


class DailyTraffic(models.Model):
    date = models.DateField("روز", unique=True)
    views = models.PositiveIntegerField("بازدید صفحه", default=0)
    visitors = models.PositiveIntegerField("بازدیدکنندهٔ یکتا", default=0)

    class Meta:
        verbose_name = "ترافیک روزانه"
        verbose_name_plural = "ترافیک روزانه"
        ordering = ["-date"]

    def __str__(self):
        return f"{self.date}: {self.views}/{self.visitors}"


class DailyVisitor(models.Model):
    date = models.DateField("روز", db_index=True)
    visitor = models.CharField("شناسهٔ ناشناس", max_length=32)

    class Meta:
        verbose_name = "بازدیدکنندهٔ روزانه"
        verbose_name_plural = "بازدیدکنندگان روزانه"
        constraints = [models.UniqueConstraint(fields=["date", "visitor"], name="unique_daily_visitor")]


class PageHitDaily(models.Model):
    date = models.DateField("روز", db_index=True)
    path = models.CharField("نشانی", max_length=200)
    count = models.PositiveIntegerField("تعداد", default=0)

    class Meta:
        verbose_name = "بازدید صفحه در روز"
        verbose_name_plural = "بازدید صفحه‌ها در روز"
        constraints = [models.UniqueConstraint(fields=["date", "path"], name="unique_daily_page_hit")]


class ActivityLog(models.Model):
    """
    دفتر فعالیت‌های پنل: چه کسی، چه زمانی، چه کاری کرد (ساخت/ویرایش/حذف/بازیابی/ورود ...).
    فقط برای اشراف مدیر است و نشانی IP یا هیچ دادهٔ حساسی در آن نگه داشته نمی‌شود.
    """

    class Action(models.TextChoices):
        CREATE = "create", "ایجاد"
        UPDATE = "update", "ویرایش"
        DELETE = "delete", "انتقال به سطل زباله"
        RESTORE = "restore", "بازیابی"
        PURGE = "purge", "حذف دائمی"
        STATUS = "status", "تغییر وضعیت"
        LOGIN = "login", "ورود"
        LOGIN_FAILED = "login_failed", "ورود ناموفق"
        CLEANUP = "cleanup", "پاک‌سازی فایل‌ها"
        LOGOUT = "logout", "خروج"
        PASSWORD = "password", "گذرواژه"
        ERROR = "error", "خطا"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name="کاربر", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    username = models.CharField("نام کاربری", max_length=150, blank=True)
    action = models.CharField("کار", max_length=14, choices=Action.choices, db_index=True)
    module = models.CharField("بخش", max_length=60, blank=True, db_index=True)
    object_id = models.PositiveBigIntegerField("شناسهٔ مورد", null=True, blank=True)
    object_repr = models.CharField("مورد", max_length=200, blank=True)
    detail = models.CharField("توضیح", max_length=255, blank=True)
    created_at = models.DateTimeField("زمان", auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = "فعالیت"
        verbose_name_plural = "فعالیت‌ها"
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"{self.username} {self.get_action_display()} {self.object_repr}"
