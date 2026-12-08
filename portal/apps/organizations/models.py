from django.contrib.contenttypes.fields import GenericRelation
from django.db import models
from django.urls import reverse

from apps.core.fields import RichTextField
from apps.core.models import ContactChannel, PublishableModel, SluggedModel
from apps.core.utils import upload_to_uuid
from apps.core.validators import AllowedFileType


class OrganizationKind(models.TextChoices):
    SECRETARIAT = "secretariat", "دبیرخانهٔ کشوری"
    QUALITY_GROUP = "quality_group", "گروه کیفیت‌بخشی"


class Organization(SluggedModel, PublishableModel):
    """دبیرخانه‌های کشوری (شیمی، مکانیک خودرو، ...) و گروه‌های کیفیت‌بخشی (درس‌پژوهی، ...)."""

    slug_source = "name"
    slug_history = True
    kind = models.CharField("نوع", max_length=15, choices=OrganizationKind.choices, db_index=True)
    name = models.CharField("نام", max_length=200)
    image = models.ImageField("تصویر", upload_to=upload_to_uuid, blank=True, validators=[AllowedFileType("image")])
    summary = models.CharField("معرفی کوتاه", max_length=500, blank=True)
    description = RichTextField("معرفی کامل", blank=True)
    specialty = models.CharField("حوزهٔ تخصصی", max_length=255, blank=True)
    system_url = models.URLField("لینک سامانهٔ مرتبط", blank=True, max_length=500)
    order = models.PositiveSmallIntegerField("ترتیب", default=0)

    contacts = GenericRelation(ContactChannel, verbose_name="راه‌های ارتباطی")

    class Meta(PublishableModel.Meta):
        verbose_name = "دبیرخانه / گروه کیفیت‌بخشی"
        verbose_name_plural = "دبیرخانه‌ها و گروه‌های کیفیت‌بخشی"
        ordering = ["kind", "order", "name"]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        name = "organizations:secretariat_detail" if self.kind == OrganizationKind.SECRETARIAT else "organizations:quality_group_detail"
        return reverse(name, args=[self.slug])

    def ensure_default_sections(self):
        """بخش‌های صفحه را (در صورت نبود) می‌سازد؛ مدیر هر کدام را فعال/غیرفعال می‌کند."""
        defaults = SectionType.defaults_for(self.kind)
        existing = set(self.sections.values_list("section_type", flat=True))
        new = [
            OrganizationSection(organization=self, section_type=t, order=i * 10)
            for i, t in enumerate(defaults)
            if t not in existing
        ]
        OrganizationSection.objects.bulk_create(new)


class SectionType(models.TextChoices):
    NEWS = "news", "اخبار"
    WEBINARS = "webinars", "وبینارها"
    RESOURCES = "resources", "منابع آموزشی"
    CONTENT = "content", "محتوای آموزشی"
    CALLS = "calls", "فراخوان‌ها"
    REPORTS = "reports", "گزارش‌ها"
    SYSTEM_LINK = "system_link", "لینک سامانهٔ مرتبط"
    CONTACT = "contact", "اطلاعات تماس"

    @classmethod
    def defaults_for(cls, kind):
        common = [cls.NEWS, cls.WEBINARS, cls.RESOURCES, cls.CONTENT, cls.CONTACT]
        if kind == OrganizationKind.QUALITY_GROUP:
            return [cls.NEWS, cls.WEBINARS, cls.RESOURCES, cls.CONTENT, cls.CALLS, cls.REPORTS, cls.SYSTEM_LINK, cls.CONTACT]
        return common


class OrganizationSection(models.Model):
    """بخش‌های اختیاری صفحهٔ دبیرخانه/گروه؛ مدیر می‌تواند هر بخش را روشن/خاموش کند."""

    organization = models.ForeignKey(
        Organization, on_delete=models.CASCADE, related_name="sections", verbose_name="دبیرخانه / گروه"
    )
    section_type = models.CharField("بخش", max_length=12, choices=SectionType.choices)
    custom_title = models.CharField("عنوان دلخواه", max_length=100, blank=True)
    is_enabled = models.BooleanField("فعال", default=True)
    items_limit = models.PositiveSmallIntegerField("تعداد آیتم نمایش", default=6)
    order = models.PositiveSmallIntegerField("ترتیب", default=0)

    class Meta:
        verbose_name = "بخش صفحه"
        verbose_name_plural = "بخش‌های صفحه"
        ordering = ["organization", "order"]
        constraints = [
            models.UniqueConstraint(fields=["organization", "section_type"], name="unique_section_per_org")
        ]

    def __str__(self):
        return f"{self.organization} — {self.title}"

    @property
    def title(self):
        return self.custom_title or self.get_section_type_display()
