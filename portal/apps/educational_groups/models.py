from django.contrib.contenttypes.fields import GenericRelation
from django.db import models
from django.urls import reverse
from django.db.models import Count, Q

from apps.core.fields import RichTextField
from apps.core.models import ContactChannel, PublishableModel, PublishableQuerySet, SluggedModel, TimeStampedModel
from apps.core.utils import upload_to_uuid
from apps.core.validators import AllowedFileType


class GroupQuerySet(PublishableQuerySet):
    def with_member_count(self):
        return self.annotate(member_count=Count("memberships", filter=Q(memberships__is_active=True), distinct=True))


class Group(SluggedModel, PublishableModel):
    """گروه درسی (در هر مقطع): ریاضی متوسطه دوم، ادبیات فارسی متوسطه اول، ..."""

    slug_source = "name"
    slug_history = True
    name = models.CharField("نام گروه", max_length=200)
    stage = models.ForeignKey(
        "curriculum.Stage", on_delete=models.PROTECT, related_name="groups", verbose_name="مقطع"
    )
    course = models.ForeignKey(
        "curriculum.Course", null=True, blank=True, on_delete=models.SET_NULL, related_name="groups",
        verbose_name="درس مرتبط",
    )
    image = models.ImageField("تصویر", upload_to=upload_to_uuid, blank=True, validators=[AllowedFileType("image")])
    summary = models.CharField("معرفی کوتاه", max_length=500, blank=True)
    description = RichTextField("معرفی گروه", blank=True)
    is_active = models.BooleanField("گروه فعال است", default=True, db_index=True)
    order = models.PositiveSmallIntegerField("ترتیب", default=0)

    members = models.ManyToManyField("people.Person", through="GroupMember", related_name="groups")
    contacts = GenericRelation(ContactChannel, verbose_name="راه‌های ارتباطی")

    objects = GroupQuerySet.as_manager()

    class Meta(PublishableModel.Meta):
        verbose_name = "گروه درسی"
        verbose_name_plural = "گروه‌های درسی"
        ordering = ["stage__order", "order", "name"]
        constraints = [models.UniqueConstraint(fields=["stage", "name"], name="unique_group_name_per_stage")]

    def __str__(self):
        return f"{self.name} ({self.stage})"

    def get_absolute_url(self):
        return reverse("educational_groups:detail", args=[self.slug])

    @property
    def head(self):
        """سرگروه فعال (یا None)."""
        m = self.memberships.filter(role=MemberRole.HEAD, is_active=True).select_related("person").first()
        return m.person if m else None

    def similar_groups(self, limit=6):
        """گروه‌های مشابه: هم‌مقطع یا هم‌درس."""
        return (
            Group.objects.published().filter(Q(stage_id=self.stage_id) | Q(course_id=self.course_id, course__isnull=False))
            .exclude(pk=self.pk)[:limit]
        )


class MemberRole(models.TextChoices):
    HEAD = "head", "سرگروه"
    DEPUTY = "deputy", "معاون / جانشین"
    MEMBER = "member", "عضو"
    ADVISOR = "advisor", "مشاور"


class GroupMember(TimeStampedModel):
    group = models.ForeignKey(Group, on_delete=models.CASCADE, related_name="memberships", verbose_name="گروه")
    person = models.ForeignKey(
        "people.Person", on_delete=models.PROTECT, related_name="memberships", verbose_name="فرد"
    )
    role = models.CharField("سمت در گروه", max_length=10, choices=MemberRole.choices, default=MemberRole.MEMBER)
    position = models.CharField("عنوان تکمیلی", max_length=150, blank=True)
    order = models.PositiveSmallIntegerField("ترتیب", default=0)
    joined_on = models.DateField("تاریخ عضویت", null=True, blank=True)
    is_active = models.BooleanField("فعال", default=True)

    class Meta:
        verbose_name = "عضو گروه"
        verbose_name_plural = "اعضای گروه"
        ordering = ["group", "order", "id"]
        constraints = [
            models.UniqueConstraint(fields=["group", "person"], name="unique_member_per_group"),
            # هر گروه حداکثر یک سرگروهِ فعال
            models.UniqueConstraint(
                fields=["group"], condition=Q(role="head", is_active=True), name="one_active_head_per_group"
            ),
        ]

    def __str__(self):
        return f"{self.person} — {self.group.name} ({self.get_role_display()})"
