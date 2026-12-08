from django.db import models
from django.urls import reverse

from apps.core.fields import RichTextField

from .base import PublishableModel, SluggedModel


class StaticPage(SluggedModel, PublishableModel):
    """
    صفحهٔ ثابت قابل‌ویرایش توسط مدیر (درباره ما، قوانین، راهنما و ...).
    اسلاگ `about` همان صفحهٔ «درباره ما» (آدرس /about/) است؛ بقیه در /pages/<slug>/ نمایش داده می‌شوند.
    """

    slug_history = True
    title = models.CharField("عنوان", max_length=200)
    lead = models.TextField("متن معرفی کوتاه (زیر عنوان)", blank=True, max_length=700)
    body = RichTextField("متن صفحه", blank=True)
    meta_description = models.CharField("توضیح سئو", max_length=160, blank=True)

    class Meta(PublishableModel.Meta):
        verbose_name = "صفحهٔ ثابت"
        verbose_name_plural = "صفحه‌های ثابت"
        ordering = ["title"]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("core:about") if self.slug == "about" else reverse("core:page", args=[self.slug])
