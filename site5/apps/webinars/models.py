from django.core.exceptions import ValidationError
from django.db import models
from django.urls import reverse
from django.utils import timezone

from apps.core.models import ContentBase, PublishableQuerySet, StageLinkedModel, TimeStampedModel, UnitLinkedModel


class ExecutionLevel(models.TextChoices):
    NATIONAL = "national", "کشوری"
    PROVINCIAL = "provincial", "استانی"
    DISTRICT = "district", "منطقه‌ای / شهرستانی"
    SCHOOL = "school", "مدرسه‌ای"


class WebinarPhase(models.TextChoices):
    """وضعیت برگزاری؛ محاسبه‌شده از زمان‌ها (ذخیره نمی‌شود تا هرگز با ساعت واقعی ناهماهنگ نشود)."""

    UPCOMING = "upcoming", "در انتظار برگزاری"
    LIVE = "live", "در حال برگزاری"
    FINISHED = "finished", "برگزارشده"
    CANCELED = "canceled", "لغوشده"


class WebinarQuerySet(PublishableQuerySet):
    def upcoming(self):
        return self.filter(is_canceled=False, starts_at__gt=timezone.now()).order_by("starts_at")

    def live(self):
        now = timezone.now()
        return self.filter(is_canceled=False, starts_at__lte=now, ends_at__gte=now)

    def finished(self):
        return self.filter(is_canceled=False, ends_at__lt=timezone.now()).order_by("-starts_at")

    def canceled(self):
        return self.filter(is_canceled=True)


class Webinar(ContentBase, UnitLinkedModel, StageLinkedModel):
    """پوستر = cover_image، توضیحات = body، فیلم ضبط‌شده/پیوست‌ها = Attachment (role=recording)."""

    starts_at = models.DateTimeField("شروع", db_index=True)
    ends_at = models.DateTimeField("پایان", db_index=True)
    execution_level = models.CharField(
        "سطح اجرا", max_length=12, choices=ExecutionLevel.choices, default=ExecutionLevel.PROVINCIAL
    )
    audience = models.CharField("مخاطبان", max_length=255, blank=True)
    registration_url = models.URLField("لینک ثبت‌نام", max_length=500, blank=True)
    join_url = models.URLField("لینک ورود به جلسه", max_length=500, blank=True)
    capacity = models.PositiveIntegerField("ظرفیت", null=True, blank=True)
    is_canceled = models.BooleanField("لغو شده", default=False, db_index=True)
    cancel_reason = models.CharField("دلیل لغو", max_length=255, blank=True)

    participants = models.ManyToManyField(
        "people.Person", through="WebinarParticipant", related_name="webinars", verbose_name="مدرسان و مجریان"
    )

    objects = WebinarQuerySet.as_manager()

    class Meta(ContentBase.Meta):
        verbose_name = "وبینار"
        verbose_name_plural = "وبینارها"
        ordering = ["-starts_at"]
        indexes = [*ContentBase.Meta.indexes, models.Index(fields=["is_canceled", "starts_at"])]
        constraints = [
            models.CheckConstraint(condition=models.Q(ends_at__gt=models.F("starts_at")), name="webinar_valid_time_range")
        ]

    def get_absolute_url(self):
        return reverse("webinars:detail", args=[self.slug])

    def clean(self):
        super().clean()
        if self.starts_at and self.ends_at and self.ends_at <= self.starts_at:
            raise ValidationError({"ends_at": "زمان پایان باید بعد از شروع باشد."})

    @property
    def phase(self):
        if self.is_canceled:
            return WebinarPhase.CANCELED
        now = timezone.now()
        if now < self.starts_at:
            return WebinarPhase.UPCOMING
        if now <= self.ends_at:
            return WebinarPhase.LIVE
        return WebinarPhase.FINISHED


class ParticipantRole(models.TextChoices):
    INSTRUCTOR = "instructor", "مدرس"
    HOST = "host", "مجری"
    GUEST = "guest", "میهمان"


class WebinarParticipant(TimeStampedModel):
    webinar = models.ForeignKey(Webinar, on_delete=models.CASCADE, related_name="webinar_participants")
    person = models.ForeignKey("people.Person", on_delete=models.PROTECT, related_name="webinar_roles")
    role = models.CharField("نقش", max_length=10, choices=ParticipantRole.choices, default=ParticipantRole.INSTRUCTOR)
    order = models.PositiveSmallIntegerField("ترتیب", default=0)

    class Meta:
        verbose_name = "مدرس / مجری وبینار"
        verbose_name_plural = "مدرسان و مجریان وبینار"
        ordering = ["webinar", "role", "order"]
        constraints = [
            models.UniqueConstraint(fields=["webinar", "person", "role"], name="unique_webinar_person_role")
        ]

    def __str__(self):
        return f"{self.person} ({self.get_role_display()})"
