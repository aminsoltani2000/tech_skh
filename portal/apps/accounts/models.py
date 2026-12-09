from django.contrib.auth.models import AbstractUser, UserManager as DjangoUserManager
from django.db import models

from apps.core.utils import upload_to_uuid
from apps.core.validators import AllowedFileType, iran_mobile_validator


class Role(models.TextChoices):
    """
    نوع حساب (تنها دو نوع واقعی دارد؛ تفاوت همکاران را «دسترسی‌های تیک‌خورده» تعیین می‌کند):
      ADMIN  = مدیر سایت (دسترسی کامل)
      STAFF  = همکار پنل (نویسنده، سرگروه درس، مسئول گواهی، ...): فقط بخش‌هایی که مدیر برایش تیک زده
      VIEWER = قدیمی: حساب فقط‌ورود. بیننده‌های عادی سایت اصلاً حساب ندارند و صفحه‌های عمومی را می‌بینند.

    «عنوان» (مثلاً سرگروه شیمی) فقط یک برچسب نمایشی است و دسترسی نمی‌دهد.
    """

    ADMIN = "admin", "مدیر سایت"
    STAFF = "staff", "همکار پنل"
    VIEWER = "viewer", "فقط ورود (قدیمی)"


# نقش‌هایی که در فرم ساخت/ویرایش کاربر انتخاب می‌شوند (VIEWER فقط برای حساب‌های قدیمی می‌ماند)
ASSIGNABLE_ROLES = (Role.ADMIN, Role.STAFF)

# ورود به پنل Django Admin و دیدن محتوای «فقط مدیران»
ROLES_WITH_PANEL_ACCESS = frozenset({Role.ADMIN})
# ورود به «داشبورد مدیریت محتوا» (/dashboard/)؛ بخش‌های قابل‌دیدن در core/permissions.py
ROLES_WITH_DASHBOARD_ACCESS = frozenset({Role.ADMIN, Role.STAFF})


class UserManager(DjangoUserManager):
    def create_superuser(self, username, email=None, password=None, **extra_fields):
        extra_fields.setdefault("role", Role.ADMIN)
        return super().create_superuser(username, email, password, **extra_fields)


class User(AbstractUser):
    role = models.CharField("نقش", max_length=10, choices=Role.choices, default=Role.VIEWER, db_index=True)
    phone = models.CharField(
        "شمارهٔ همراه", max_length=11, unique=True, null=True, blank=True, validators=[iran_mobile_validator]
    )
    title = models.CharField(
        "عنوان / سمت", max_length=100, blank=True,
        help_text="فقط برای نمایش و شناخت؛ مثلاً «سرگروه شیمی» یا «مسئول گواهی». دسترسی را تیک‌ها تعیین می‌کنند.",
    )
    module_perms = models.JSONField(
        "بخش‌های مجاز", default=list, blank=True,
        help_text="کلید بخش‌های داشبورد که این همکار می‌تواند در آن‌ها کار کند (فقط برای «همکار پنل»).",
    )
    can_publish = models.BooleanField(
        "انتشار مستقیم", default=False,
        help_text="اگر روشن باشد، محتوای خودش را بدون تأیید مدیر منتشر می‌کند.",
    )
    avatar = models.ImageField(
        "تصویر پروفایل", upload_to=upload_to_uuid, blank=True, validators=[AllowedFileType("image")]
    )

    objects = UserManager()

    class Meta:
        verbose_name = "کاربر"
        verbose_name_plural = "کاربران"

    def __str__(self):
        return self.get_full_name() or self.username

    @property
    def is_admin_role(self):
        return self.role == Role.ADMIN

    @property
    def has_dashboard_access(self):
        return self.is_active and self.role in ROLES_WITH_DASHBOARD_ACCESS

    @property
    def is_staff_role(self):
        return self.role == Role.STAFF

    @property
    def allowed_modules(self):
        """کلید بخش‌های مجاز همکار (برای مدیر: همه، جداگانه در permissions بررسی می‌شود)."""
        return frozenset(self.module_perms or ())

    def can_use_module(self, key):
        return self.is_active and self.role == Role.STAFF and key in self.allowed_modules

    @property
    def login_method_label(self):
        if self.has_usable_password():
            return "گذرواژه" + (" + پیامک" if self.phone else "")
        return "پیامک" if self.phone else "—"

    @property
    def has_panel_access(self):
        return self.is_active and self.role in ROLES_WITH_PANEL_ACCESS

    def _sync_permission_flags(self):
        """
        نقش، تنها منبع حقیقت دسترسی است؛ پرچم‌های is_staff/is_superuser از روی آن همگام می‌شوند
        تا هیچ‌گاه «نقش = بیننده» اما «is_superuser = True» نداشته باشیم.
        """
        if self._state.adding and self.is_superuser:
            self.role = Role.ADMIN  # مسیر createsuperuser؛ در ویرایش‌های بعدی «نقش» تعیین‌کننده است
        if self.role == Role.ADMIN:
            self.is_staff = True
            self.is_superuser = True
        else:
            self.is_staff = False
            self.is_superuser = False

    def save(self, *args, **kwargs):
        self._sync_permission_flags()
        self.phone = self.phone or None  # '' → NULL (برای یکتایی)
        if not isinstance(self.module_perms, list):
            self.module_perms = []
        if (update_fields := kwargs.get("update_fields")) is not None:
            kwargs["update_fields"] = {*update_fields, "is_staff", "is_superuser", "role"}
        super().save(*args, **kwargs)
