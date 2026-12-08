from django.db.models import Prefetch

from apps.core.models import ContactChannel
from apps.curriculum.models import Stage

from .models import Group, GroupMember, MemberRole


def public_groups(user):
    """فهرست گروه‌ها: تعداد اعضا با annotate و سرگروه با Prefetch ⇒ تعداد Query ثابت."""
    heads = GroupMember.objects.filter(role=MemberRole.HEAD, is_active=True).select_related("person")
    return (
        Group.objects.visible_to(user)
        .select_related("stage", "course")
        .defer("description")
        .with_member_count()
        .prefetch_related(Prefetch("memberships", queryset=heads, to_attr="head_memberships"))
    )


def group_detail_queryset(user):
    members = GroupMember.objects.filter(is_active=True).select_related("person").order_by("order", "id")
    return (
        Group.objects.visible_to(user)
        .select_related("stage", "course")
        .prefetch_related(
            Prefetch("memberships", queryset=members, to_attr="active_members"),
            Prefetch("contacts", queryset=ContactChannel.objects.filter(is_public=True).order_by("order", "id"), to_attr="public_contacts"),
        )
    )


def group_activity(group, user, limit=5):
    """آخرین محتواهای متصل به گروه (۴ Query ثابت)."""
    from apps.educational_content.selectors import public_content_list
    from apps.news.selectors import public_news_list
    from apps.teacher_resources.selectors import public_resource_list
    from apps.webinars.selectors import public_webinar_list

    return {
        "news": list(public_news_list(user).filter(groups=group).order_by("-published_at", "-id")[:limit]),
        "webinars": list(public_webinar_list(user).filter(groups=group).order_by("-starts_at", "-id")[:limit]),
        "resources": list(public_resource_list(user).filter(groups=group).order_by("-published_at", "-id")[:limit]),
        "contents": list(public_content_list(user).filter(groups=group).order_by("-published_at", "-id")[:limit]),
    }


def active_stages():
    return Stage.objects.filter(is_active=True)
