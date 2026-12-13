from django.contrib.contenttypes.fields import GenericRelation
from django.core.exceptions import ValidationError
from django.db import models
from django.urls import reverse
from django.utils.html import strip_tags
from django.utils.text import Truncator

from apps.core.fields import RichTextField
from apps.core.models import Attachment, PublishableModel, TimeStampedModel, UnitLinkedModel
from apps.core.utils import upload_to_uuid
from apps.core.validators import AllowedFileType
from apps.curriculum.models import CurriculumLinkedModel


class QuestionType(models.TextChoices):
    FILE = "file", "فایل نمونه سؤال"
    MULTIPLE_CHOICE = "mcq", "چهارگزینه‌ای / چندگزینه‌ای"
    TRUE_FALSE = "true_false", "درست / نادرست"
    SHORT_ANSWER = "short", "کوتاه‌پاسخ"
    DESCRIPTIVE = "descriptive", "تشریحی"
    FILL_BLANK = "fill_blank", "جای‌خالی"
    MATCHING = "matching", "جورکردنی"


class Difficulty(models.TextChoices):
    EASY = "easy", "آسان"
    MEDIUM = "medium", "متوسط"
    HARD = "hard", "دشوار"


OPTION_TYPES = (QuestionType.MULTIPLE_CHOICE, QuestionType.TRUE_FALSE)


class Question(CurriculumLinkedModel, UnitLinkedModel, PublishableModel):
    """سؤال؛ از PublishableModel گردش انتشار و سطح دسترسی را می‌گیرد (عنوان/اسلاگ ندارد)."""

    title = models.CharField(
        "عنوان", max_length=255,
        help_text="مثلاً «نمونه سؤال شیمی یازدهم تجربی فصل ۱ و ۲ و ۳». مقطع، پایه، رشته و درس زیر عنوان خودکار نمایش داده می‌شود.",
    )
    summary = models.TextField("توضیحات", blank=True, max_length=1000)
    view_count = models.PositiveIntegerField("تعداد بازدید", default=0, editable=False)
    text = RichTextField("صورت سؤال / متن کامل", blank=True)
    question_type = models.CharField(
        "نوع سؤال", max_length=12, choices=QuestionType.choices, default=QuestionType.FILE, db_index=True
    )
    difficulty = models.CharField(
        "سطح دشواری", max_length=8, choices=Difficulty.choices, default=Difficulty.MEDIUM, db_index=True
    )
    score = models.DecimalField("بارم", max_digits=5, decimal_places=2, null=True, blank=True)
    estimated_minutes = models.PositiveSmallIntegerField("زمان پیشنهادی پاسخ (دقیقه)", null=True, blank=True)
    answer = RichTextField("پاسخ تشریحی / کلید", blank=True)
    source = models.CharField("منبع (کتاب، آزمون، ...)", max_length=255, blank=True)
    academic_year = models.ForeignKey(
        "core.AcademicYear", verbose_name="سال تحصیلی", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="questions",
    )
    author = models.ForeignKey(
        "people.Person", verbose_name="طراح", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="questions",
    )
    tags = models.ManyToManyField("core.Tag", verbose_name="برچسب‌ها", blank=True, related_name="questions")
    attachments = GenericRelation(Attachment, verbose_name="پیوست‌ها (شکل، فایل)")

    class Meta(PublishableModel.Meta):
        verbose_name = "سؤال"
        verbose_name_plural = "سؤال‌ها"
        ordering = ["-created_at"]
        indexes = [
            *PublishableModel.Meta.indexes,
            models.Index(fields=["course", "difficulty"]),
            models.Index(fields=["question_type"]),
            models.Index(fields=["-view_count"]),
        ]

    def __str__(self):
        return self.title or f"#{self.pk or '—'} " + Truncator(strip_tags(self.text)).chars(60)

    @property
    def seo_title(self):
        return self.title or f"سؤال {self.code}"

    def get_absolute_url(self):
        return reverse("question_bank:question_detail", args=[self.pk])

    @property
    def file_attachments(self):
        """پیوست‌های عمومیِ قابل دریافت (فایل/لینک)؛ نیازمند prefetch با to_attr=public_attachments."""
        return [a for a in getattr(self, "public_attachments", []) if a.kind in ("file", "link")]

    @property
    def file_ext(self):
        for a in self.file_attachments:
            name = a.original_name or a.url or ""
            if a.file and "." in name:
                return name.rsplit(".", 1)[-1].upper()[:5]
        return ""

    @property
    def code(self):
        return f"Q-{self.pk:06d}" if self.pk else ""

    def validate_options(self):
        """برای سؤال‌های گزینه‌ای: حداقل ۲ گزینه و دقیقاً یک گزینهٔ صحیح (در فرم ادمین فراخوانی می‌شود)."""
        if self.question_type not in OPTION_TYPES:
            return
        options = list(self.options.all())
        if len(options) < 2:
            raise ValidationError("سؤال گزینه‌ای حداقل دو گزینه لازم دارد.")
        if sum(o.is_correct for o in options) != 1:
            raise ValidationError("دقیقاً یک گزینه باید صحیح باشد.")


class QuestionOption(TimeStampedModel):
    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name="options", verbose_name="سؤال")
    text = RichTextField("متن گزینه")
    image = models.ImageField("تصویر گزینه", upload_to=upload_to_uuid, blank=True, validators=[AllowedFileType("image")])
    is_correct = models.BooleanField("گزینهٔ صحیح", default=False)
    order = models.PositiveSmallIntegerField("ترتیب", default=0)

    class Meta:
        verbose_name = "گزینه"
        verbose_name_plural = "گزینه‌ها"
        ordering = ["question", "order", "id"]
        constraints = [
            # بیش از یک گزینهٔ صحیح برای هر سؤال در سطح دیتابیس ممنوع
            models.UniqueConstraint(fields=["question"], condition=models.Q(is_correct=True), name="one_correct_option")
        ]

    def __str__(self):
        return Truncator(strip_tags(self.text)).chars(40)
