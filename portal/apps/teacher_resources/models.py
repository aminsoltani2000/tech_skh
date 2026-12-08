from django.db import models

from django.urls import reverse

from apps.core.models import ContentBase, SluggedModel, StageLinkedModel, UnitLinkedModel


class ResourceCategory(SluggedModel):
    slug_source = "name"
    name = models.CharField("نام", max_length=120)
    parent = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.CASCADE, related_name="children", verbose_name="دستهٔ والد"
    )
    description = models.CharField("توضیح", max_length=500, blank=True)
    order = models.PositiveSmallIntegerField("ترتیب", default=0)
    is_active = models.BooleanField("فعال", default=True)

    class Meta:
        verbose_name = "دستهٔ منابع معلمان"
        verbose_name_plural = "دسته‌های منابع معلمان"
        ordering = ["order", "name"]

    def __str__(self):
        return f"{self.parent} ‹ {self.name}" if self.parent_id else self.name


class ResourceType(models.TextChoices):
    ARTICLE = "article", "مقاله"
    VIDEO = "video", "فیلم آموزشی"
    LESSON_NOTE = "lesson_note", "درسنامه"
    PRESENTATION = "presentation", "ارائه / اسلاید"
    FILE = "file", "فایل"
    OTHER = "other", "سایر"


class TeacherResource(ContentBase, UnitLinkedModel, StageLinkedModel):
    """محتوای آموزشی برای ارتقای دانش و مهارت معلم (جدا از بانک محتوای درسی دانش‌آموزی)."""

    category = models.ForeignKey(
        ResourceCategory, verbose_name="دسته", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="resources",
    )
    resource_type = models.CharField(
        "نوع محتوا", max_length=14, choices=ResourceType.choices, default=ResourceType.ARTICLE, db_index=True
    )
    grades = models.ManyToManyField("curriculum.Grade", verbose_name="پایه‌ها", blank=True, related_name="teacher_resources")
    courses = models.ManyToManyField("curriculum.Course", verbose_name="دروس", blank=True, related_name="teacher_resources")

    class Meta(ContentBase.Meta):
        verbose_name = "محتوای آموزش معلمان"
        verbose_name_plural = "محتواهای آموزش معلمان"

    def get_absolute_url(self):
        return reverse("teacher_resources:detail", args=[self.slug])
