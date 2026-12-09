from django.conf import settings
from django.db import models

from apps.core.models import TimeStampedModel
from apps.core.utils import upload_to_uuid
from apps.core.validators import AllowedFileType


class Person(TimeStampedModel):
    """
    پروفایل شخص (نویسنده، مدرس، مجری، سرگروه، عضو گروه).
    الزامی به داشتن حساب کاربری نیست؛ در صورت وجود حساب، با `user` وصل می‌شود.
    اطلاعات تماس به‌طور پیش‌فرض خصوصی است.
    """

    first_name = models.CharField("نام", max_length=100)
    last_name = models.CharField("نام خانوادگی", max_length=100)
    title = models.CharField("عنوان / سمت", max_length=150, blank=True, help_text="مثلاً: دبیر فیزیک، کارشناس فناوری")
    workplace = models.CharField("محل خدمت", max_length=200, blank=True)
    photo = models.ImageField("تصویر", upload_to=upload_to_uuid, blank=True, validators=[AllowedFileType("image")])
    bio = models.TextField("معرفی کوتاه", blank=True, max_length=2000)

    email = models.EmailField("ایمیل", blank=True)
    phone = models.CharField("تلفن", max_length=20, blank=True)
    show_contact_publicly = models.BooleanField("نمایش عمومی اطلاعات تماس", default=False)

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, verbose_name="حساب کاربری", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="person",
    )
    is_active = models.BooleanField("فعال", default=True)

    class Meta:
        verbose_name = "شخص"
        verbose_name_plural = "افراد"
        ordering = ["last_name", "first_name"]
        indexes = [models.Index(fields=["last_name", "first_name"])]

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}".strip()

    def __str__(self):
        return self.full_name
