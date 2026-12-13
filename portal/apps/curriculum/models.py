"""
طبقه‌بندی آموزشی مشترک: مقطع ← پایه / رشته ← درس ← فصل ← مبحث.
وبینار، محتوا، بانک سؤال و گروه‌ها همه به همین ساختار وصل می‌شوند (یک منبع حقیقت).
"""
from django.core.exceptions import ValidationError
from django.db import models
from django.urls import reverse

from apps.core.utils import generate_unique_slug
from apps.core.models import SluggedModel


class Stage(SluggedModel):
    """مقطع: ابتدایی، متوسطه اول، متوسطه دوم، هنرستان."""

    slug_source = "name"
    name = models.CharField("نام مقطع", max_length=100, unique=True)
    order = models.PositiveSmallIntegerField("ترتیب", default=0)
    is_active = models.BooleanField("فعال", default=True)

    class Meta:
        verbose_name = "مقطع"
        verbose_name_plural = "مقاطع"
        ordering = ["order", "name"]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("educational_groups:level", args=[self.slug])


class Grade(models.Model):
    """پایه: هفتم، هشتم، دهم، ..."""

    stage = models.ForeignKey(Stage, on_delete=models.PROTECT, related_name="grades", verbose_name="مقطع")
    name = models.CharField("نام پایه", max_length=50)
    slug = models.SlugField("اسلاگ", max_length=60, blank=True)
    order = models.PositiveSmallIntegerField("ترتیب", default=0)

    class Meta:
        verbose_name = "پایه"
        verbose_name_plural = "پایه‌ها"
        ordering = ["stage__order", "order"]
        constraints = [
            models.UniqueConstraint(fields=["stage", "name"], name="unique_grade_per_stage"),
            models.UniqueConstraint(fields=["stage", "slug"], name="unique_grade_slug_per_stage"),
        ]

    def __str__(self):
        return f"{self.name} ({self.stage})"

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = generate_unique_slug(self, self.name, Grade._base_manager.filter(stage_id=self.stage_id))
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("educational_content:grade", args=[self.stage.slug, self.slug])


class StudyField(SluggedModel):
    """رشته: ریاضی‌فیزیک، علوم تجربی، علوم انسانی، شاخهٔ فنی، شاخهٔ کاردانش ..."""

    slug_source = "name"
    name = models.CharField("نام رشته", max_length=100, unique=True)
    stages = models.ManyToManyField(Stage, verbose_name="مقاطع", blank=True, related_name="study_fields")
    order = models.PositiveSmallIntegerField("ترتیب", default=0)
    is_active = models.BooleanField("فعال", default=True)

    class Meta:
        verbose_name = "رشته"
        verbose_name_plural = "رشته‌ها"
        ordering = ["order", "name"]

    def __str__(self):
        return self.name


class Course(models.Model):
    """درس (در هر مقطع جداگانه: «ریاضی» متوسطه اول با «ریاضی» متوسطه دوم یکی نیست)."""

    stage = models.ForeignKey(Stage, on_delete=models.PROTECT, related_name="courses", verbose_name="مقطع")
    name = models.CharField("نام درس", max_length=150)
    slug = models.SlugField("اسلاگ", max_length=160, blank=True)
    order = models.PositiveSmallIntegerField("ترتیب", default=0)
    is_active = models.BooleanField("فعال", default=True)

    class Meta:
        verbose_name = "درس"
        verbose_name_plural = "درس‌ها"
        ordering = ["stage__order", "order", "name"]
        constraints = [
            models.UniqueConstraint(fields=["stage", "name"], name="unique_course_name_per_stage"),
            models.UniqueConstraint(fields=["stage", "slug"], name="unique_course_slug_per_stage"),
        ]

    def __str__(self):
        return f"{self.name} ({self.stage})"

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = generate_unique_slug(self, self.name, Course._base_manager.filter(stage_id=self.stage_id))
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("educational_content:subject", args=[self.stage.slug, self.slug])


class Chapter(models.Model):
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="chapters", verbose_name="درس")
    grade = models.ForeignKey(
        Grade, null=True, blank=True, on_delete=models.SET_NULL, related_name="chapters", verbose_name="پایه"
    )
    title = models.CharField("عنوان فصل", max_length=200)
    order = models.PositiveSmallIntegerField("ترتیب", default=0)

    class Meta:
        verbose_name = "فصل"
        verbose_name_plural = "فصل‌ها"
        ordering = ["course", "order"]

    def __str__(self):
        return f"{self.title} — {self.course.name}"

    def clean(self):
        if self.grade_id and self.course_id and self.grade.stage_id != self.course.stage_id:
            raise ValidationError({"grade": "پایه باید از همان مقطعِ درس باشد."})


class Topic(models.Model):
    chapter = models.ForeignKey(Chapter, on_delete=models.CASCADE, related_name="topics", verbose_name="فصل")
    title = models.CharField("عنوان مبحث", max_length=200)
    order = models.PositiveSmallIntegerField("ترتیب", default=0)

    class Meta:
        verbose_name = "مبحث"
        verbose_name_plural = "مباحث"
        ordering = ["chapter", "order"]

    def __str__(self):
        return self.title


class CurriculumLinkedModel(models.Model):
    """
    پایهٔ انتزاعی برای مدل‌هایی که به یک نقطه از درخت آموزشی وصل می‌شوند (محتوای درسی، سؤال).
    سازگاری سلسله‌مراتب (فصل متعلق به همان درس و ...) در clean() بررسی می‌شود.
    """

    course = models.ForeignKey(
        Course, verbose_name="درس", on_delete=models.PROTECT, related_name="%(app_label)s_%(class)s_set"
    )
    grade = models.ForeignKey(
        Grade, verbose_name="پایه", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="%(app_label)s_%(class)s_set",
    )
    study_field = models.ForeignKey(
        StudyField, verbose_name="رشته", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="%(app_label)s_%(class)s_set",
    )
    chapter = models.ForeignKey(
        Chapter, verbose_name="فصل", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="%(app_label)s_%(class)s_set",
    )
    topic = models.ForeignKey(
        Topic, verbose_name="مبحث", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="%(app_label)s_%(class)s_set",
    )

    class Meta:
        abstract = True

    @property
    def classification_parts(self):
        """مقطع ← پایه ← رشته ← درس (فقط مواردی که پر هستند) برای خط طبقه‌بندی زیر عنوان؛ مثل «متوسطه دوم · یازدهم · علوم تجربی · شیمی»."""
        parts = []
        if self.course_id:
            parts.append(self.course.stage.name)
        if self.grade_id:
            parts.append(self.grade.name)
        if self.study_field_id:
            parts.append(self.study_field.name)
        if self.course_id:
            parts.append(self.course.name)
        return parts

    def clean(self):
        super().clean()
        errors = {}
        if self.course_id:
            if self.grade_id and self.grade.stage_id != self.course.stage_id:
                errors["grade"] = "پایه باید از همان مقطعِ درس باشد."
            if self.chapter_id and self.chapter.course_id != self.course_id:
                errors["chapter"] = "فصل باید متعلق به درس انتخاب‌شده باشد."
        if self.topic_id and self.chapter_id and self.topic.chapter_id != self.chapter_id:
            errors["topic"] = "مبحث باید متعلق به فصل انتخاب‌شده باشد."
        if errors:
            raise ValidationError(errors)
