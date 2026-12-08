"""ارتباط‌های مشترک بین محتواها و واحدهای سازمانی/آموزشی (هر محتوا فقط یک‌بار ثبت می‌شود)."""
from django.db import models


class UnitLinkedModel(models.Model):
    """اتصال چندبه‌چند محتوا به دبیرخانه‌ها/گروه‌های کیفیت‌بخشی و گروه‌های درسی."""

    organizations = models.ManyToManyField(
        "organizations.Organization", verbose_name="دبیرخانه‌ها / گروه‌های کیفیت‌بخشی", blank=True,
        related_name="%(app_label)s_%(class)s_set",
    )
    groups = models.ManyToManyField(
        "educational_groups.Group", verbose_name="گروه‌های درسی", blank=True,
        related_name="%(app_label)s_%(class)s_set",
    )

    class Meta:
        abstract = True


class StageLinkedModel(models.Model):
    """مخاطب بر اساس مقطع (ابتدایی/متوسطه اول/متوسطه دوم/هنرستان)."""

    stages = models.ManyToManyField(
        "curriculum.Stage", verbose_name="مقاطع", blank=True, related_name="%(app_label)s_%(class)s_set"
    )

    class Meta:
        abstract = True
