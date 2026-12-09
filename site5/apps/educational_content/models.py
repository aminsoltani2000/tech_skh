from django.db import models
from django.urls import reverse

from apps.core.models import ContentBase, UnitLinkedModel
from apps.curriculum.models import CurriculumLinkedModel


class ResourceKind(models.TextChoices):
    BOOK = "book", "کتاب"
    NOTE = "note", "جزوه"
    LESSON = "lesson", "درسنامه"
    VIDEO = "video", "فیلم آموزشی"
    AUDIO = "audio", "صوت"
    SAMPLE_QUESTIONS = "sample_questions", "نمونه سؤال"
    SOFTWARE = "software", "نرم‌افزار"
    INFOGRAPHIC = "infographic", "اینفوگرافیک"
    OTHER = "other", "سایر"


class EducationalContent(ContentBase, CurriculumLinkedModel, UnitLinkedModel):
    """
    محتوای درسی دانش‌آموزی طبقه‌بندی‌شده بر اساس درس/پایه/رشته/فصل/مبحث.
    فایل اصلی = پیوستی با is_primary=True؛ تعداد دریافت روی خود پیوست نگه داشته می‌شود.
    """

    resource_kind = models.CharField(
        "نوع منبع", max_length=18, choices=ResourceKind.choices, default=ResourceKind.NOTE, db_index=True
    )

    class Meta(ContentBase.Meta):
        verbose_name = "محتوای آموزشی درسی"
        verbose_name_plural = "محتواهای آموزشی درسی"
        indexes = [*ContentBase.Meta.indexes, models.Index(fields=["course", "resource_kind"])]

    def get_absolute_url(self):
        return reverse("educational_content:detail", args=[self.slug])

    @property
    def primary_attachment(self):
        return self.attachments.filter(is_primary=True).first()
