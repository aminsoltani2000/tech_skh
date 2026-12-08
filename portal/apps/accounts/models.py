from django.contrib.auth.models import AbstractUser, UserManager as DjangoUserManager
from django.db import models

from apps.core.utils import upload_to_uuid
from apps.core.validators import AllowedFileType, iran_mobile_validator


class Role(models.TextChoices):
    """
    نقش‌های سامانه (تنها منبع حقیقت دسترسی):
      ADMIN      = مدیر (دسترسی کامل)
      AUTHOR     = نویسنده (ثبت محتوا و ویرایش پیش‌نویس‌های خودش؛ انتشار با مدیر)
      GROUP_HEAD = سرگروه (مثل نویسنده + مدیریت محتوای گروه‌هایی که سرگروه فعالشان است)
      VIEWER     = کاربر بیننده (ورود به سایت و دیدن محتوای «فقط کاربران واردشده»، بدون داشبورد)

    افزودن نقش جدید: یک مقدار اینجا، سپس ROLES_WITH_DASHBOARD_ACCESS و قواعد core/permissions.py.
    """

    ADMIN = "admin", "مدیر"
    AUTHOR = "author", "نویسنده"
    GROUP_HEAD = "group_head", "سرگروه"
    VIEWER = "viewer", "کاربر بیننده"


# ورود به پنل Django Admin و دیدن محتوای «فقط مدیران»
ROLES_WITH_PANEL_ACCESS = frozenset({Role.ADMIN})
# ورود به «داشبورد مدیریت محتوا» (/dashboard/)؛ دامنهٔ دقیق هر نقش در core/permissions.py
ROLES_WITH_DASHBOARD_ACCESS = frozenset({Role.ADMIN, Role.AUTHOR, Role.GROUP_HEAD})


class UserManager(DjangoUserManager):
    def create_superuser(self, username, email=None, password=None, **extra_fields):
        extra_fields.setdefault("role", Role.ADMIN)
        return super().create_superuser(username, email, password, **extra_fields)


class User(AbstractUser):
    role = models.CharField("نقش", max_length=10, choices=Role.choices, default=Role.VIEWER, db_index=True)
    phone = models.CharField(
        "شمارهٔ همراه", max_length=11, unique=True, null=True, blank=True, validators=[iran_mobile_validator]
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
        if (update_fields := kwargs.get("update_fields")) is not None:
            kwargs["update_fields"] = {*update_fields, "is_staff", "is_superuser", "role"}
        super().save(*args, **kwargs)
