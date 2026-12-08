"""Queryهای خواندنی مشترک (Query Layer). هر View عمومی فقط از selectorها داده می‌گیرد."""
from django.db.models import Prefetch

from .models import Attachment


def public_attachments_prefetch():
    """پیوست‌های عمومیِ یک شیء؛ با to_attr تا در قالب Query اضافه نزند: {{ obj.public_attachments }}"""
    return Prefetch(
        "attachments", queryset=Attachment.objects.filter(is_public=True).order_by("order", "id"),
        to_attr="public_attachments",
    )


def content_list(qs):
    """فهرست محتوا: بدون متن کامل (body) و با نویسنده در همان Query."""
    return qs.select_related("author").defer("body", "meta_title", "meta_description")


def content_detail(qs):
    return qs.select_related("author").prefetch_related("tags", public_attachments_prefetch())


def get_static_page(slug, user):
    from .models import StaticPage

    return StaticPage.objects.visible_to(user).filter(slug=slug).first()


def site_stats(user):
    """اعداد «پرتال در یک نگاه»؛ ۵ شمارش ساده (صفحه‌ای که از آن استفاده می‌کند کش می‌شود)."""
    from apps.educational_content.models import EducationalContent
    from apps.educational_groups.models import Group
    from apps.organizations.models import Organization
    from apps.question_bank.models import Question
    from apps.teacher_resources.models import TeacherResource
    from apps.webinars.models import Webinar

    return [
        ("گروه درسی", Group.objects.visible_to(user).count()),
        ("دبیرخانه و گروه کیفیت‌بخشی", Organization.objects.visible_to(user).count()),
        ("وبینار", Webinar.objects.visible_to(user).count()),
        ("محتوای آموزشی", EducationalContent.objects.visible_to(user).count() + TeacherResource.objects.visible_to(user).count()),
        ("سؤال در بانک سؤالات", Question.objects.visible_to(user).count()),
    ]
