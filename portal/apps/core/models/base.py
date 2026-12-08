"""
لایهٔ مدل‌های انتزاعی (Abstract) — ستون فقرات همهٔ ماژول‌ها.

    TimeStampedModel ─┐
    UserStampedModel ─┴─► PublishableModel ──► ContentBase  (خبر، وبینار، محتوا، گزارش، ...)
                                         └───► (سؤال، گروه، دبیرخانه)  ← بدون عنوان/متن
    SluggedModel  ──────────────────────────► ContentBase

هر ماژول فقط فیلدهای اختصاصی خودش را اضافه می‌کند.
"""
from django.conf import settings
from django.apps import apps as django_apps
from django.contrib.contenttypes.fields import GenericRelation
from django.contrib.contenttypes.models import ContentType
from django.db import models
from django.utils import timezone

from apps.core.fields import RichTextField
from apps.core.utils import generate_unique_slug, upload_to_uuid
from apps.core.validators import AllowedFileType


class PublishStatus(models.TextChoices):
    DRAFT = "draft", "پیش‌نویس"
    REVIEW = "review", "در انتظار تأیید"
    PUBLISHED = "published", "منتشرشده"
    ARCHIVED = "archived", "بایگانی‌شده"


class Visibility(models.TextChoices):
    PUBLIC = "public", "عمومی"
    MEMBERS = "members", "فقط کاربران واردشده"
    PRIVATE = "private", "فقط مدیران"


def visibility_field(default=Visibility.PUBLIC):
    return models.CharField(
        "سطح دسترسی", max_length=10, choices=Visibility.choices, default=default, db_index=True
    )


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField("تاریخ ایجاد", auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField("آخرین ویرایش", auto_now=True)

    class Meta:
        abstract = True


class UserStampedModel(models.Model):
    """ثبت‌کننده و آخرین ویرایشگر (در ادمین به‌صورت خودکار پر می‌شود)."""

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name="ثبت‌کننده", null=True, blank=True, editable=False,
        on_delete=models.SET_NULL, related_name="+",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name="آخرین ویرایشگر", null=True, blank=True, editable=False,
        on_delete=models.SET_NULL, related_name="+",
    )

    class Meta:
        abstract = True


class SluggedModel(models.Model):
    """
    اسلاگ ASCII یکتا (استاندارد پروژه: اسلاگ انگلیسی معنادار، مثل ai-in-education).
    اگر خالی بماند، از روی `slug_source` آوانگاری می‌شود. اگر `slug_history=True` باشد و اسلاگ
    پس از ایجاد تغییر کند، آدرس قدیمی در SlugRedirect ثبت می‌شود تا ۳۰۱ بدهد.
    """

    slug_source = "title"
    slug_history = False
    slug = models.SlugField(
        "نشانی (اسلاگ)", max_length=180, unique=True, blank=True,
        help_text="انگلیسی و معنادار، مثلاً ai-in-education. پس از انتشار تغییر ندهید؛ خالی = خودکار.",
    )

    class Meta:
        abstract = True

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._original_slug = self.__dict__.get("slug", "")

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = generate_unique_slug(self, getattr(self, self.slug_source))
        old = self._original_slug
        super().save(*args, **kwargs)
        if self.slug_history and old and old != self.slug:
            redirect_model = django_apps.get_model("core", "SlugRedirect")
            ct = ContentType.objects.get_for_model(self, for_concrete_model=False)
            redirect_model.objects.update_or_create(content_type=ct, old_slug=old, defaults={"object_id": self.pk})
            redirect_model.objects.filter(content_type=ct, old_slug=self.slug).delete()
        self._original_slug = self.slug


class PublishableQuerySet(models.QuerySet):
    def alive(self):
        """حذف‌نشده (Soft Delete)."""
        return self.filter(deleted_at__isnull=True)

    def published(self):
        """منتشرشده، حذف‌نشده و زمان انتشارش رسیده (پشتیبانی از انتشار زمان‌بندی‌شده)."""
        return self.filter(
            status=PublishStatus.PUBLISHED, published_at__lte=timezone.now(), deleted_at__isnull=True
        )

    def visible_to(self, user):
        """آنچه این کاربر مجاز به دیدن است: منتشرشده + سطح دسترسی متناسب با نقش."""
        levels = [Visibility.PUBLIC]
        if user is not None and getattr(user, "is_authenticated", False):
            levels.append(Visibility.MEMBERS)
            if getattr(user, "has_panel_access", False):
                levels.append(Visibility.PRIVATE)
        return self.published().filter(visibility__in=levels)

    def drafts(self):
        return self.filter(status=PublishStatus.DRAFT)

    def in_review(self):
        return self.filter(status=PublishStatus.REVIEW)

    def archived(self):
        return self.filter(status=PublishStatus.ARCHIVED)


class PublishableModel(TimeStampedModel, UserStampedModel):
    """
    گردش انتشار مشترک: پیش‌نویس → در انتظار تأیید → منتشرشده → بایگانی.
    published_at در آینده = انتشار زمان‌بندی‌شده.
    """

    status = models.CharField(
        "وضعیت", max_length=10, choices=PublishStatus.choices, default=PublishStatus.DRAFT, db_index=True
    )
    visibility = visibility_field()
    published_at = models.DateTimeField(
        "تاریخ انتشار", null=True, blank=True, db_index=True,
        help_text="خالی = لحظهٔ انتشار. تاریخ آینده = انتشار زمان‌بندی‌شده.",
    )
    deleted_at = models.DateTimeField("تاریخ حذف", null=True, blank=True, editable=False, db_index=True)

    objects = PublishableQuerySet.as_manager()

    class Meta:
        abstract = True
        indexes = [models.Index(fields=["status", "published_at"])]

    def save(self, *args, **kwargs):
        if self.status == PublishStatus.PUBLISHED and not self.published_at:
            self.published_at = timezone.now()
            update_fields = kwargs.get("update_fields")
            if update_fields is not None:
                kwargs["update_fields"] = {*update_fields, "published_at"}
        super().save(*args, **kwargs)

    def soft_delete(self, user=None):
        """حذف نرم: رکورد و اسلاگ حفظ می‌شود، اما در هیچ فهرست/صفحه‌ای دیده نمی‌شود."""
        self.deleted_at = timezone.now()
        if user is not None:
            self.updated_by = user
        self.save(update_fields=["deleted_at", "updated_by", "updated_at"] if user else ["deleted_at", "updated_at"])

    @property
    def is_live(self):
        return (
            self.deleted_at is None
            and self.status == PublishStatus.PUBLISHED
            and self.published_at is not None
            and self.published_at <= timezone.now()
        )

    def publish(self, user=None):
        self.status = PublishStatus.PUBLISHED
        if user is not None:
            self.updated_by = user
        self.save()

    def archive(self, user=None):
        self.status = PublishStatus.ARCHIVED
        if user is not None:
            self.updated_by = user
        self.save()


class ContentBase(SluggedModel, PublishableModel):
    slug_history = True

    """
    پایهٔ همهٔ محتواهای «مقاله‌مانند»: عنوان، خلاصه، متن، تصویر شاخص، نویسنده، برچسب،
    پیوست‌ها (فایل/تصاویر/فیلم/لینک) از طریق core.Attachment.
    """

    title = models.CharField("عنوان", max_length=255)
    subtitle = models.CharField("عنوان فرعی", max_length=255, blank=True)
    summary = models.TextField("خلاصه", blank=True, max_length=1000)
    body = RichTextField("متن کامل", blank=True)

    cover_image = models.ImageField(
        "تصویر شاخص", upload_to=upload_to_uuid, blank=True, validators=[AllowedFileType("image")]
    )
    cover_alt = models.CharField("متن جایگزین تصویر", max_length=255, blank=True)

    author = models.ForeignKey(
        "people.Person", verbose_name="نویسنده", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="%(app_label)s_%(class)s_set",
    )
    tags = models.ManyToManyField(
        "core.Tag", verbose_name="برچسب‌ها", blank=True, related_name="%(app_label)s_%(class)s_set"
    )
    attachments = GenericRelation("core.Attachment", verbose_name="پیوست‌ها")

    is_featured = models.BooleanField("نمایش ویژه (صفحهٔ اصلی)", default=False, db_index=True)
    view_count = models.PositiveIntegerField("تعداد بازدید", default=0, editable=False)

    meta_title = models.CharField("عنوان سئو", max_length=70, blank=True)
    meta_description = models.CharField("توضیح سئو", max_length=160, blank=True)

    class Meta(PublishableModel.Meta):
        abstract = True
        ordering = ["-published_at", "-created_at"]

    def __str__(self):
        return self.title

    @property
    def seo_title(self):
        return self.meta_title or self.title

    @property
    def seo_description(self):
        return self.meta_description or self.summary[:160]
