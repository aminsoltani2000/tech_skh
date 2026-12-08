from django.db import models

from django.urls import reverse

from apps.core.models import ContentBase, SluggedModel, UnitLinkedModel, Visibility, visibility_field


class ReportCategory(SluggedModel):
    slug_source = "name"
    name = models.CharField("نام", max_length=120)
    parent = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.CASCADE, related_name="children", verbose_name="دستهٔ والد"
    )
    order = models.PositiveSmallIntegerField("ترتیب", default=0)
    is_active = models.BooleanField("فعال", default=True)

    class Meta:
        verbose_name = "دستهٔ گزارش"
        verbose_name_plural = "دسته‌های گزارش"
        ordering = ["order", "name"]

    def __str__(self):
        return self.name


class Report(ContentBase, UnitLinkedModel):
    """گزارش فعالیت گروه‌ها/دبیرخانه‌ها (مثلاً گزارش درس‌پژوهی). پیش‌فرض: فقط کاربران واردشده."""

    visibility = visibility_field(Visibility.MEMBERS)
    category = models.ForeignKey(
        ReportCategory, verbose_name="دسته", null=True, blank=True, on_delete=models.SET_NULL, related_name="reports"
    )
    academic_year = models.ForeignKey(
        "core.AcademicYear", verbose_name="سال تحصیلی", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="reports",
    )
    report_date = models.DateField("تاریخ گزارش", null=True, blank=True, db_index=True)

    class Meta(ContentBase.Meta):
        verbose_name = "گزارش"
        verbose_name_plural = "گزارش‌ها"

    def get_absolute_url(self):
        return reverse("reports:detail", args=[self.slug])
