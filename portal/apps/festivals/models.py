from django.core.exceptions import ValidationError
from django.db import models
from django.urls import reverse
from django.utils import timezone

from apps.core.fields import RichTextField
from apps.core.models import ContentBase, StageLinkedModel, UnitLinkedModel, TimeStampedModel, Attachment
from django.contrib.contenttypes.fields import GenericRelation


class FestivalType(models.TextChoices):
    FESTIVAL = "festival", "جشنواره"
    CALL = "call", "فراخوان"
    COMPETITION = "competition", "مسابقه"
    CONFERENCE = "conference", "همایش"
    EXHIBITION = "exhibition", "نمایشگاه"


class FestivalPhase(models.TextChoices):
    UPCOMING = "upcoming", "به‌زودی"
    OPEN = "open", "در حال دریافت آثار"
    CLOSED = "closed", "مهلت پایان‌یافته"
    RESULTS = "results", "نتایج اعلام شده"


class Festival(ContentBase, UnitLinkedModel, StageLinkedModel):
    """
    شیوه‌نامه، فرم‌ها و پوستر = Attachment با نقش مربوط (guideline / form / poster).
    نتایج = FestivalResult.
    """

    festival_type = models.CharField(
        "نوع", max_length=12, choices=FestivalType.choices, default=FestivalType.FESTIVAL, db_index=True
    )
    academic_year = models.ForeignKey(
        "core.AcademicYear", verbose_name="سال تحصیلی", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="festivals",
    )
    organizer = models.CharField("برگزارکننده", max_length=255, blank=True)
    audience = models.CharField("مخاطبان", max_length=255, blank=True)
    starts_on = models.DateField("تاریخ شروع", null=True, blank=True)
    submission_deadline = models.DateField("مهلت ارسال آثار", null=True, blank=True, db_index=True)
    ends_on = models.DateField("تاریخ پایان", null=True, blank=True)
    registration_url = models.URLField("لینک ثبت‌نام / ارسال اثر", max_length=500, blank=True)

    class Meta(ContentBase.Meta):
        verbose_name = "جشنواره / فراخوان"
        verbose_name_plural = "جشنواره‌ها و فراخوان‌ها"
        indexes = [*ContentBase.Meta.indexes, models.Index(fields=["festival_type", "academic_year"])]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(starts_on__isnull=True) | models.Q(ends_on__isnull=True)
                | models.Q(ends_on__gte=models.F("starts_on")),
                name="festival_valid_date_range",
            )
        ]

    def get_absolute_url(self):
        return reverse("festivals:detail", args=[self.slug])

    def clean(self):
        super().clean()
        if self.starts_on and self.ends_on and self.ends_on < self.starts_on:
            raise ValidationError({"ends_on": "تاریخ پایان نباید قبل از شروع باشد."})
        if self.starts_on and self.submission_deadline and self.submission_deadline < self.starts_on:
            raise ValidationError({"submission_deadline": "مهلت ارسال نباید قبل از شروع باشد."})

    @property
    def phase(self):
        today = timezone.localdate()
        # اگر queryset با annotate(has_published_results) آمده باشد، Query اضافه نمی‌زنیم (N+1 نشود)
        has_results = getattr(self, "has_published_results", None)
        if has_results is None:
            has_results = self.results.filter(is_published=True).exists()
        if has_results:
            return FestivalPhase.RESULTS
        if self.starts_on and today < self.starts_on:
            return FestivalPhase.UPCOMING
        if self.submission_deadline and today > self.submission_deadline:
            return FestivalPhase.CLOSED
        return FestivalPhase.OPEN


class FestivalResult(TimeStampedModel):
    """اعلام نتایج؛ هر رکورد می‌تواند متن و فایل (لوح، فهرست برگزیدگان) داشته باشد."""

    festival = models.ForeignKey(Festival, on_delete=models.CASCADE, related_name="results", verbose_name="جشنواره")
    title = models.CharField("عنوان", max_length=255)
    body = RichTextField("متن", blank=True)
    is_published = models.BooleanField("منتشر شود", default=False, db_index=True)
    published_at = models.DateTimeField("تاریخ انتشار", null=True, blank=True)
    order = models.PositiveSmallIntegerField("ترتیب", default=0)
    attachments = GenericRelation(Attachment, verbose_name="پیوست‌ها")

    class Meta:
        verbose_name = "نتیجهٔ جشنواره"
        verbose_name_plural = "نتایج جشنواره‌ها"
        ordering = ["festival", "order", "-published_at"]

    def __str__(self):
        return f"{self.title} — {self.festival}"

    def save(self, *args, **kwargs):
        if self.is_published and not self.published_at:
            self.published_at = timezone.now()
        super().save(*args, **kwargs)
