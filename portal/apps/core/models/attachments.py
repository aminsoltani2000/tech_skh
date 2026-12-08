from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.core.validators import EmailValidator, URLValidator
from django.db import models
from django.db.models import Q

from apps.core.embeds import video_embed_url
from apps.core.utils import upload_to_uuid
from apps.core.validators import AllowedFileType, validate_embed_host

from .base import TimeStampedModel


class AttachmentKind(models.TextChoices):
    FILE = "file", "فایل (PDF، Word، ...)"
    IMAGE = "image", "تصویر"
    VIDEO = "video", "فیلم"
    AUDIO = "audio", "صوت"
    LINK = "link", "لینک خارجی"


class AttachmentRole(models.TextChoices):
    GENERAL = "general", "عمومی"
    GUIDELINE = "guideline", "شیوه‌نامه"
    FORM = "form", "فرم"
    POSTER = "poster", "پوستر"
    RESULT = "result", "نتایج"
    RECORDING = "recording", "فیلم ضبط‌شده"
    GALLERY = "gallery", "گالری تصاویر"
    SOURCE = "source", "منبع / مرجع"


class Attachment(TimeStampedModel):
    """
    پیوست عمومی برای هر مدل (خبر، وبینار، محتوا، سؤال، جشنواره، ...) با GenericForeignKey.
    یک جدول برای فایل، تصاویر گالری، فیلم، صوت و لینک خارجی؛ بدون جدول جدا برای هر ماژول.
    """

    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE, related_name="+")
    object_id = models.PositiveBigIntegerField()
    content_object = GenericForeignKey("content_type", "object_id")

    kind = models.CharField("نوع", max_length=10, choices=AttachmentKind.choices, default=AttachmentKind.FILE)
    role = models.CharField("نقش", max_length=12, choices=AttachmentRole.choices, default=AttachmentRole.GENERAL)
    title = models.CharField("عنوان", max_length=255, blank=True)
    caption = models.CharField("توضیح", max_length=500, blank=True)
    file = models.FileField("فایل", upload_to=upload_to_uuid, blank=True, max_length=255)
    external_url = models.URLField("نشانی خارجی", max_length=500, blank=True)

    original_name = models.CharField("نام اصلی فایل", max_length=255, blank=True, editable=False)
    file_size = models.PositiveBigIntegerField("حجم (بایت)", default=0, editable=False)
    is_primary = models.BooleanField("فایل اصلی", default=False)
    is_public = models.BooleanField("نمایش عمومی", default=True)
    order = models.PositiveSmallIntegerField("ترتیب", default=0)
    download_count = models.PositiveIntegerField("تعداد دریافت", default=0, editable=False)

    class Meta:
        verbose_name = "پیوست"
        verbose_name_plural = "پیوست‌ها"
        ordering = ["order", "id"]
        indexes = [models.Index(fields=["content_type", "object_id"])]
        constraints = [
            # برای هر شیء حداکثر یک «فایل اصلی»
            models.UniqueConstraint(
                fields=["content_type", "object_id"], condition=Q(is_primary=True), name="one_primary_attachment"
            )
        ]

    def __str__(self):
        return self.title or self.original_name or self.external_url or f"پیوست {self.pk}"

    @property
    def url(self):
        return self.file.url if self.file else self.external_url

    def clean(self):
        kind = self.kind
        has_file, has_url = bool(self.file), bool(self.external_url)
        if has_file and has_url:
            raise ValidationError("یا فایل بارگذاری کنید یا نشانی خارجی بدهید؛ نه هر دو.")
        if kind == AttachmentKind.LINK:
            if not has_url:
                raise ValidationError({"external_url": "برای لینک خارجی، نشانی الزامی است."})
        elif kind in (AttachmentKind.VIDEO, AttachmentKind.AUDIO):
            if not (has_file or has_url):
                raise ValidationError("فایل یا نشانی خارجی (آپارات و ...) الزامی است.")
            if has_url:
                validate_embed_host(self.external_url)
                if kind == AttachmentKind.VIDEO and not video_embed_url(self.external_url):
                    raise ValidationError(
                        {"external_url": "نشانی ویدئو شناخته نشد. لینک صفحهٔ ویدئو را بدهید، مثل "
                                         "https://www.aparat.com/v/xxxxx یا لینک یوتیوب/ویمئو."}
                    )
        elif not has_file:
            raise ValidationError({"file": "بارگذاری فایل الزامی است."})
        if has_file:
            AllowedFileType(kind)(self.file)  # پسوند و حجم بر اساس نوع

    def save(self, *args, **kwargs):
        if self.file:
            self.file_size = getattr(self.file, "size", 0) or 0
            if not self.original_name:
                self.original_name = self.file.name.rsplit("/", 1)[-1][:255]
        super().save(*args, **kwargs)


class ChannelType(models.TextChoices):
    PHONE = "phone", "تلفن"
    EMAIL = "email", "ایمیل"
    WEBSITE = "website", "وب‌سایت"
    BLOG = "blog", "وبلاگ"
    SHAD = "shad", "شاد"
    EITAA = "eitaa", "ایتا"
    BALE = "bale", "بله"
    TELEGRAM = "telegram", "تلگرام"
    INSTAGRAM = "instagram", "اینستاگرام"
    APARAT = "aparat", "آپارات"


class ContactChannel(models.Model):
    """راه ارتباطی عمومی (برای گروه درسی، دبیرخانه، گروه کیفیت‌بخشی)."""

    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE, related_name="+")
    object_id = models.PositiveBigIntegerField()
    content_object = GenericForeignKey("content_type", "object_id")

    channel_type = models.CharField("نوع", max_length=10, choices=ChannelType.choices)
    value = models.CharField("مقدار (نشانی یا شماره)", max_length=255)
    label = models.CharField("برچسب نمایشی", max_length=100, blank=True)
    order = models.PositiveSmallIntegerField("ترتیب", default=0)
    is_public = models.BooleanField("نمایش عمومی", default=True)

    class Meta:
        verbose_name = "راه ارتباطی"
        verbose_name_plural = "راه‌های ارتباطی"
        ordering = ["order", "id"]
        indexes = [models.Index(fields=["content_type", "object_id"])]

    def __str__(self):
        return f"{self.get_channel_type_display()}: {self.value}"

    def clean(self):
        v = (self.value or "").strip()
        if self.channel_type == ChannelType.EMAIL:
            EmailValidator()(v)
        elif self.channel_type == ChannelType.PHONE:
            if not v.replace("+", "").replace("-", "").replace(" ", "").isdigit():
                raise ValidationError({"value": "شمارهٔ تلفن نامعتبر است."})
        else:
            URLValidator(schemes=["http", "https"])(v)  # فقط http/https (بدون javascript:)
        self.value = v


class ViewDaily(models.Model):
    """شمارندهٔ بازدید روزانه برای هر شیء (مبنای «گزارش بازدید»)."""

    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE, related_name="+")
    object_id = models.PositiveBigIntegerField()
    date = models.DateField("روز", db_index=True)
    count = models.PositiveIntegerField("تعداد", default=0)

    class Meta:
        verbose_name = "بازدید روزانه"
        verbose_name_plural = "بازدیدهای روزانه"
        constraints = [
            models.UniqueConstraint(fields=["content_type", "object_id", "date"], name="unique_daily_view")
        ]
