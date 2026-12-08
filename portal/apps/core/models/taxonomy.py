from django.db import models

from .base import SluggedModel


class Tag(SluggedModel):
    slug_source = "name"
    name = models.CharField("برچسب", max_length=60, unique=True)

    class Meta:
        verbose_name = "برچسب"
        verbose_name_plural = "برچسب‌ها"
        ordering = ["name"]

    def __str__(self):
        return self.name


class AcademicYear(models.Model):
    """سال تحصیلی؛ مثلاً start_year=1405 → «1405-1406»."""

    start_year = models.PositiveSmallIntegerField("سال شروع (شمسی)", unique=True)
    is_current = models.BooleanField("سال تحصیلی جاری", default=False)

    class Meta:
        verbose_name = "سال تحصیلی"
        verbose_name_plural = "سال‌های تحصیلی"
        ordering = ["-start_year"]
        constraints = [
            # حداکثر یک سال تحصیلی جاری
            models.UniqueConstraint(
                fields=["is_current"], condition=models.Q(is_current=True), name="one_current_academic_year"
            )
        ]

    @property
    def end_year(self):
        return self.start_year + 1

    def __str__(self):
        return f"{self.start_year}-{self.end_year}"


class SlugRedirect(models.Model):
    """اسلاگ‌های قدیمی؛ برای تغییر آدرس بدون از دست رفتن لینک‌ها (Redirect 301)."""

    content_type = models.ForeignKey("contenttypes.ContentType", on_delete=models.CASCADE, related_name="+")
    object_id = models.PositiveBigIntegerField()
    old_slug = models.SlugField("اسلاگ قدیمی", max_length=180)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "ریدایرکت اسلاگ"
        verbose_name_plural = "ریدایرکت‌های اسلاگ"
        constraints = [models.UniqueConstraint(fields=["content_type", "old_slug"], name="unique_old_slug_per_type")]
