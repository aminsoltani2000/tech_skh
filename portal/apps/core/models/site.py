from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from apps.core.utils import upload_to_uuid
from apps.core.validators import AllowedFileType, validate_safe_link

from .base import TimeStampedModel, Visibility, visibility_field


class Menu(TimeStampedModel):
    """منو (سربرگ، پابرگ، ...). محتوای منو را مدیر در پنل می‌چیند؛ قالب با key آن را می‌خواند."""

    key = models.SlugField("کلید", unique=True, help_text="مثلاً main یا footer؛ قالب با همین کلید منو را می‌خواند.")
    name = models.CharField("نام", max_length=100)

    class Meta:
        verbose_name = "منو"
        verbose_name_plural = "منوها"

    def __str__(self):
        return self.name


class MenuItem(models.Model):
    menu = models.ForeignKey(Menu, on_delete=models.CASCADE, related_name="items", verbose_name="منو")
    parent = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.CASCADE, related_name="children", verbose_name="زیرمنوی"
    )
    title = models.CharField("عنوان", max_length=100)
    url = models.CharField("نشانی", max_length=500, validators=[validate_safe_link])
    icon = models.CharField("آیکن", max_length=50, blank=True)
    order = models.PositiveSmallIntegerField("ترتیب", default=0)
    open_in_new_tab = models.BooleanField("باز شدن در تب جدید", default=False)
    visibility = visibility_field()
    is_active = models.BooleanField("فعال", default=True)
    separator_before = models.BooleanField(
        "خط جداکننده بالای این آیتم", default=False,
        help_text="فقط برای زیرمنوها: یک خط، این آیتم را از آیتم‌های بالاترش جدا می‌کند.",
    )

    class Meta:
        verbose_name = "آیتم منو"
        verbose_name_plural = "آیتم‌های منو"
        ordering = ["menu", "order", "id"]

    def __str__(self):
        return self.title

    def clean(self):
        if self.parent_id:
            if self.parent_id == self.pk:
                raise ValidationError("آیتم نمی‌تواند زیرمنوی خودش باشد.")
            if self.parent.menu_id != self.menu_id:
                raise ValidationError("منوی والد باید همان منو باشد.")
            if self.parent.parent_id:
                raise ValidationError("حداکثر دو سطح منو پشتیبانی می‌شود.")


class BannerPlacement(models.TextChoices):
    HOME_HERO = "home_hero", "اسلایدر / بنر اصلی صفحهٔ اول"
    HOME_SIDE = "home_side", "بنر کناری صفحهٔ اول"
    SIDEBAR = "sidebar", "ستون کناری صفحات داخلی"


class BannerQuerySet(models.QuerySet):
    def active(self):
        now = timezone.now()
        return self.filter(is_active=True).filter(
            models.Q(starts_at__isnull=True) | models.Q(starts_at__lte=now),
            models.Q(ends_at__isnull=True) | models.Q(ends_at__gte=now),
        )


class Banner(TimeStampedModel):
    placement = models.CharField("محل نمایش", max_length=12, choices=BannerPlacement.choices, db_index=True)
    title = models.CharField("عنوان", max_length=150)
    subtitle = models.CharField("زیرعنوان", max_length=255, blank=True)
    image = models.ImageField("تصویر", upload_to=upload_to_uuid, validators=[AllowedFileType("image")])
    mobile_image = models.ImageField(
        "تصویر موبایل", upload_to=upload_to_uuid, blank=True, validators=[AllowedFileType("image")]
    )
    alt_text = models.CharField("متن جایگزین", max_length=255, blank=True)
    link_url = models.CharField("لینک", max_length=500, blank=True, validators=[validate_safe_link])
    button_text = models.CharField("متن دکمه", max_length=50, blank=True)
    order = models.PositiveSmallIntegerField("ترتیب", default=0)
    is_active = models.BooleanField("فعال", default=True)
    starts_at = models.DateTimeField("شروع نمایش", null=True, blank=True)
    ends_at = models.DateTimeField("پایان نمایش", null=True, blank=True)

    objects = BannerQuerySet.as_manager()

    class Meta:
        verbose_name = "بنر"
        verbose_name_plural = "بنرها"
        ordering = ["placement", "order", "-created_at"]

    def __str__(self):
        return self.title

    def clean(self):
        if self.starts_at and self.ends_at and self.ends_at <= self.starts_at:
            raise ValidationError({"ends_at": "پایان نمایش باید بعد از شروع باشد."})


class RelatedSystem(TimeStampedModel):
    """«سامانه‌های مرتبط»: ارزیابی، پایش، ثبت گزارش و ...؛ داخلی یا لینک به سامانهٔ بیرونی."""

    title = models.CharField("عنوان", max_length=150)
    description = models.CharField("توضیح کوتاه", max_length=500, blank=True)
    url = models.CharField("نشانی", max_length=500, validators=[validate_safe_link])
    logo = models.ImageField("لوگو / آیکن", upload_to=upload_to_uuid, blank=True, validators=[AllowedFileType("image")])
    is_external = models.BooleanField("سامانهٔ بیرونی", default=True)
    open_in_new_tab = models.BooleanField("باز شدن در تب جدید", default=True)
    visibility = visibility_field(Visibility.PUBLIC)
    order = models.PositiveSmallIntegerField("ترتیب", default=0)
    is_active = models.BooleanField("فعال", default=True)

    class Meta:
        verbose_name = "سامانهٔ مرتبط"
        verbose_name_plural = "سامانه‌های مرتبط"
        ordering = ["order", "title"]

    def __str__(self):
        return self.title
