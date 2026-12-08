from django.db import models

from django.urls import reverse

from apps.core.models import ContentBase, SluggedModel, StageLinkedModel, UnitLinkedModel


class NewsCategory(SluggedModel):
    """نوع خبر: اطلاعیه، خبر آموزشی، فراخوان، بخشنامه، گزارش رویداد، ..."""

    slug_source = "name"
    name = models.CharField("نام", max_length=100, unique=True)
    order = models.PositiveSmallIntegerField("ترتیب", default=0)
    is_active = models.BooleanField("فعال", default=True)

    class Meta:
        verbose_name = "دستهٔ خبر"
        verbose_name_plural = "دسته‌های خبر"
        ordering = ["order", "name"]

    def __str__(self):
        return self.name


class NewsPriority(models.TextChoices):
    NORMAL = "normal", "عادی"
    IMPORTANT = "important", "مهم"
    URGENT = "urgent", "فوری"


class News(ContentBase, UnitLinkedModel, StageLinkedModel):
    category = models.ForeignKey(
        NewsCategory, verbose_name="نوع خبر", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="news",
    )
    priority = models.CharField(
        "اولویت", max_length=10, choices=NewsPriority.choices, default=NewsPriority.NORMAL, db_index=True
    )
    is_pinned = models.BooleanField("سنجاق‌شده در بالای فهرست", default=False)

    class Meta(ContentBase.Meta):
        verbose_name = "خبر"
        verbose_name_plural = "اخبار"
        ordering = ["-is_pinned", "-published_at", "-created_at"]
        indexes = [*ContentBase.Meta.indexes, models.Index(fields=["category", "priority"])]

    def get_absolute_url(self):
        return reverse("news:detail", args=[self.slug])
