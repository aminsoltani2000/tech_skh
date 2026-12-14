import secrets

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.core.models import TimeStampedModel
from apps.core.utils import upload_to_uuid

from .design import external_variables


class CertKind(models.TextChoices):
    CERTIFICATE = "certificate", "گواهی"
    APPRECIATION = "appreciation", "تقدیرنامه"


class Signer(TimeStampedModel):
    """امضاکنندهٔ ذخیره‌شده (امضا یک‌بار بارگذاری می‌شود و در همهٔ قالب‌ها قابل استفاده است). مهر و نشان جدا نگه‌داری می‌شود (Stamp)."""

    name = models.CharField("نام امضاکننده", max_length=120)
    title = models.CharField("سمت", max_length=160, blank=True, help_text="مثلاً «مدیرکل آموزش‌وپرورش خراسان جنوبی»")
    signature = models.ImageField("تصویر امضا", upload_to=upload_to_uuid)
    is_active = models.BooleanField("فعال", default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+", editable=False
    )

    class Meta:
        verbose_name = "امضاکننده"
        verbose_name_plural = "امضاکننده‌ها"
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} — {self.title}" if self.title else self.name


class Stamp(TimeStampedModel):
    """مهر یا نشان ذخیره‌شده (مثل مهر اداره یا آرم)؛ مستقل از امضاکننده. یک‌بار بارگذاری و در هر قالب انتخاب می‌شود."""

    name = models.CharField("نام مهر / نشان", max_length=120, help_text="مثلاً «مهر اداره‌کل» یا «آرم آموزش‌وپرورش»")
    image = models.ImageField("تصویر مهر / نشان", upload_to=upload_to_uuid)
    is_active = models.BooleanField("فعال", default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+", editable=False
    )

    class Meta:
        verbose_name = "مهر و نشان"
        verbose_name_plural = "مهر و نشان‌ها"
        ordering = ["name"]

    def __str__(self):
        return self.name


class CertTemplate(TimeStampedModel):
    """قالب گواهی/تقدیرنامه: تصویر پس‌زمینه + عناصر چیده‌شده (متن غنی، امضا، مهر، QR). قابل استفادهٔ دوباره."""

    title = models.CharField("عنوان قالب", max_length=150)
    kind = models.CharField("نوع", max_length=14, choices=CertKind.choices, default=CertKind.CERTIFICATE)
    background = models.ImageField("تصویر پس‌زمینه", upload_to=upload_to_uuid)
    width_px = models.PositiveIntegerField(default=0)
    height_px = models.PositiveIntegerField(default=0)
    design = models.JSONField("طرح (عناصر)", default=list, blank=True)
    version = models.PositiveIntegerField(default=1)
    is_active = models.BooleanField("فعال", default=True)
    is_ready = models.BooleanField("قالب آماده", default=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+", editable=False
    )

    class Meta:
        verbose_name = "قالب گواهی"
        verbose_name_plural = "قالب‌های گواهی"
        ordering = ["-updated_at"]

    def __str__(self):
        return self.title

    @property
    def variables(self) -> list:
        return external_variables(self.design)

    @property
    def signer_ids(self) -> set:
        return {el.get("signer") for el in (self.design or []) if el.get("type") == "signature" and el.get("signer")}

    @property
    def stamp_ids(self) -> set:
        return {el.get("stamp") for el in (self.design or []) if el.get("type") == "stamp" and el.get("stamp")}


# ───────────────────────── پروژه، افراد و گواهی‌های صادرشده ─────────────────────────
def _new_slug() -> str:
    return secrets.token_urlsafe(9)


def new_verify_id() -> str:
    """شناسهٔ تصادفی و غیرقابل‌حدس استعلام (داخل QR). حدود ۱۲۸ بیت."""
    return secrets.token_urlsafe(16)


class ProjectStatus(models.TextChoices):
    DRAFT = "draft", "پیش‌نویس"
    CONFIGURING = "configuring", "در حال تنظیم"
    READY = "ready", "آماده صدور"
    ACTIVE = "active", "فعال"
    INACTIVE = "inactive", "غیرفعال"
    ARCHIVED = "archived", "بایگانی‌شده"


class LookupMode(models.TextChoices):
    EITHER = "either", "کد ملی یا شمارهٔ پرسنلی"
    NATIONAL = "national", "فقط کد ملی"
    PERSONNEL = "personnel", "فقط شمارهٔ پرسنلی"


class LetterMode(models.TextChoices):
    FIXED = "fixed", "شماره و سریال (دستی)"
    COLUMN = "column", "از ستون اکسل"
    SERIAL = "serial", "همان شمارهٔ گواهی"


class IssuerKind(models.TextChoices):
    """صادرکنندهٔ دوره: یک مدرس یا یک آموزشگاه/موسسه/اداره (ممکن است دوره را فرد مشخصی برگزار نکرده باشد)."""

    INSTITUTE = "institute", "آموزشگاه / موسسه / اداره"
    INSTRUCTOR = "instructor", "مدرس"


class CourseScope(models.TextChoices):
    """نوع دوره (برای گواهی): همان نام‌گذاری سطح اجرای وبینارها."""

    NATIONAL = "national", "کشوری"
    PROVINCIAL = "provincial", "استانی"
    DISTRICT = "district", "منطقه‌ای / شهرستانی"


class EduLevel(models.TextChoices):
    ALL = "all", "همهٔ مقاطع"
    PRIMARY = "primary", "ابتدایی"
    LOWER_SECONDARY = "lower_secondary", "متوسطه اول"
    UPPER_SECONDARY = "upper_secondary", "متوسطه دوم"
    VOCATIONAL = "vocational", "هنرستان"


class AppreciationType(models.TextChoices):
    """نوع تقدیرنامه: اختصاصی (برای فرد/افراد مشخص؛ در فهرست عمومی نمی‌آید) یا عمومی."""

    PUBLIC = "public", "عمومی"
    PRIVATE = "private", "اختصاصی"


class CertProject(TimeStampedModel):
    """
    پروژهٔ صدور گواهی: عنوان + قالب + فهرست افراد (دائمی) + تنظیمات صدور.
    فایل نهایی گواهی هر فرد هرگز ذخیره نمی‌شود؛ در لحظهٔ درخواست از روی همین اطلاعات ساخته می‌شود.
    """

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+", editable=False
    )
    title = models.CharField("عنوان پروژه", max_length=200)
    description = models.TextField("توضیحات", blank=True, max_length=2000)
    status = models.CharField("وضعیت", max_length=12, choices=ProjectStatus.choices, default=ProjectStatus.DRAFT, db_index=True)
    template = models.ForeignKey(CertTemplate, null=True, blank=True, on_delete=models.PROTECT, related_name="projects")
    sheet = models.CharField(max_length=120, blank=True)
    columns = models.JSONField(default=list, blank=True)
    column_map = models.JSONField(default=dict, blank=True)
    name_pattern = models.CharField("الگوی نام", max_length=200, blank=True)
    issue_date = models.DateField("تاریخ صدور", null=True, blank=True)
    letter_mode = models.CharField("روش شمارهٔ نامه", max_length=8, choices=LetterMode.choices, default=LetterMode.FIXED)
    letter_number = models.CharField(
        "شمارهٔ نامه", max_length=60, blank=True,
        help_text="حالت «شماره و سریال»: خود شماره؛ حالت «از ستون اکسل»: نام ستون؛ حالت «همان شمارهٔ گواهی»: بدون استفاده.")
    letter_serial = models.CharField(
        "سریال نامه", max_length=12, blank=True,
        help_text="فقط رقم. اگر پر باشد، شمارهٔ نامه به شکل «شماره/سریال» چاپ می‌شود (مثلاً ۵۵۶۵۷۵/۲۱).")
    letter_serial_increment = models.BooleanField(
        "سریال برای هر گواهی یکی زیاد شود", default=False,
        help_text="گواهی اول ۵۵۶۵۷۵/۲۱، دوم ۵۵۶۵۷۵/۲۲ و همین‌طور ادامه.")
    issuer_name = models.CharField("نام صادرکننده", max_length=160, blank=True)
    issuer_kind = models.CharField("صادرکننده", max_length=10, choices=IssuerKind.choices, default=IssuerKind.INSTITUTE)
    instructor_name = models.CharField("آموزش‌دهنده", max_length=160, blank=True,
                                       help_text="اختیاری؛ اگر دوره مدرس مشخصی ندارد خالی بماند.")
    executed_from = models.DateField("شروع اجرای دوره", null=True, blank=True)
    executed_to = models.DateField("پایان اجرای دوره", null=True, blank=True)
    edu_level = models.CharField("مقطع آموزشی", max_length=16, choices=EduLevel.choices, blank=True)
    course_scope = models.CharField("نوع دوره", max_length=10, choices=CourseScope.choices, blank=True)
    appreciation_type = models.CharField("نوع تقدیرنامه", max_length=8, choices=AppreciationType.choices, blank=True)
    is_listed = models.BooleanField("نمایش در فهرست عمومی گواهی‌های صادرشده", default=True)
    national_col = models.CharField("ستون کد ملی", max_length=120, blank=True)
    personnel_col = models.CharField("ستون شمارهٔ پرسنلی", max_length=120, blank=True)
    lookup_mode = models.CharField("روش دریافت توسط فرد", max_length=10, choices=LookupMode.choices, default=LookupMode.EITHER)
    ignore_warnings = models.BooleanField("چشم‌پوشی از هشدارها", default=False)
    public_slug = models.CharField(max_length=24, unique=True, default=_new_slug, editable=False)
    activated_at = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        verbose_name = "پروژهٔ گواهی"
        verbose_name_plural = "پروژه‌های گواهی"
        ordering = ["-updated_at"]

    def __str__(self):
        return self.title

    @property
    def is_active(self) -> bool:
        return self.status == ProjectStatus.ACTIVE

    @property
    def is_locked(self) -> bool:
        """پس از فعال‌سازی، قالب و فایل افراد قفل است (تغییر = غیرفعال‌کردن یا کپی قالب)."""
        return self.status == ProjectStatus.ACTIVE

    @property
    def kind(self) -> str:
        """گواهی یا تقدیرنامه؛ از قالب انتخاب‌شده خوانده می‌شود (قبل از انتخاب قالب: گواهی)."""
        return self.template.kind if self.template_id else CertKind.CERTIFICATE

    @property
    def is_appreciation(self) -> bool:
        return self.kind == CertKind.APPRECIATION

    @property
    def is_publicly_listed(self) -> bool:
        """در فهرست عمومی می‌آید؟ فقط پروژهٔ فعال که مدیر نمایش را نبسته و تقدیرنامهٔ اختصاصی نیست."""
        if self.status != ProjectStatus.ACTIVE or not self.is_listed:
            return False
        return not (self.is_appreciation and self.appreciation_type == AppreciationType.PRIVATE)


class Participant(models.Model):
    """یک ردیف از فهرست افراد (دائمی). کلیدهای جست‌وجو نرمال‌شده‌اند."""

    project = models.ForeignKey(CertProject, on_delete=models.CASCADE, related_name="participants")
    row_no = models.PositiveIntegerField()
    data = models.JSONField(default=dict)
    name = models.CharField(max_length=200, blank=True)
    national_key = models.CharField(max_length=64, blank=True)
    personnel_key = models.CharField(max_length=64, blank=True)
    skipped = models.BooleanField(default=False)

    class Meta:
        ordering = ["row_no"]
        constraints = [models.UniqueConstraint(fields=["project", "row_no"], name="cert_participant_row_uniq")]
        indexes = [
            models.Index(fields=["project", "national_key"], name="cert_part_nat_idx"),
            models.Index(fields=["project", "personnel_key"], name="cert_part_per_idx"),
            # جست‌وجوی سراسری «گواهی‌های من» (بدون مشخص‌بودن پروژه)
            models.Index(fields=["national_key"], name="cert_part_nat_all_idx"),
            models.Index(fields=["personnel_key"], name="cert_part_per_all_idx"),
        ]


class CertStatus(models.TextChoices):
    VALID = "valid", "معتبر"
    REVOKED = "revoked", "باطل‌شده"


class Certificate(models.Model):
    """شناسنامهٔ گواهی صادرشده (شماره، شناسهٔ استعلام و وضعیت). تصویر/PDF هرگز ذخیره نمی‌شود."""

    project = models.ForeignKey(CertProject, on_delete=models.CASCADE, related_name="certificates")
    participant = models.OneToOneField(Participant, on_delete=models.CASCADE, related_name="certificate")
    serial = models.CharField("شمارهٔ گواهی", max_length=40, unique=True)
    letter = models.CharField("شمارهٔ نامه (ثبت‌شده)", max_length=80, blank=True)
    letter_seq = models.PositiveIntegerField("سریال نامه (عددی)", null=True, blank=True)
    verify_id = models.CharField(max_length=40, unique=True, default=new_verify_id, editable=False)
    status = models.CharField(max_length=8, choices=CertStatus.choices, default=CertStatus.VALID, db_index=True)
    issued_at = models.DateTimeField(default=timezone.now)
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    revoke_reason = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["serial"]

    @property
    def is_valid(self) -> bool:
        return self.status == CertStatus.VALID


class AccessKind(models.TextChoices):
    RECEIPT_OK = "receipt_ok", "دریافت موفق"
    RECEIPT_FAIL = "receipt_fail", "جست‌وجوی ناموفق"
    DOWNLOAD_PNG = "dl_png", "دانلود PNG"
    DOWNLOAD_PDF = "dl_pdf", "دانلود PDF"
    VERIFY = "verify", "استعلام QR"
    ERROR = "error", "خطای تولید"


class CertAccessLog(models.Model):
    """آمار فقط‌شمارشی (بدون کد ملی و بدون فایل) برای مدیریت و عیب‌یابی."""

    project = models.ForeignKey(CertProject, on_delete=models.CASCADE, related_name="access_logs")
    kind = models.CharField(max_length=12, choices=AccessKind.choices, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]


class SerialCounter(models.Model):
    """شمارندهٔ شمارهٔ گواهی برای هر پیشوند (مثل CERT-1405-). فقط بالا می‌رود؛ پس شماره‌ای هرگز دوباره استفاده نمی‌شود،
    حتی اگر پروژه یا گواهی‌اش حذف شده باشد."""

    prefix = models.CharField(max_length=40, primary_key=True)
    last = models.PositiveIntegerField(default=0)

    def __str__(self):
        return f"{self.prefix}{self.last:04d}"
