"""
مجوزهای سطح شیء (Object-Level) برای داشبورد.

  مدیر        : همه‌چیز
  نویسنده     : محتوایی که خودش ساخته؛ ویرایش فقط تا قبل از انتشار (پیش‌نویس/در انتظار تأیید)
  سرگروه      : مثل نویسنده + محتوای متصل به گروه‌هایی که سرگروه فعال آن‌هاست + ویرایش معرفی همان گروه‌ها
  بیننده      : هیچ دسترسی داشبوردی

قاعدهٔ طلایی: دسترسی نداشتن = ۴۰۴ (وجود رکورد فاش نمی‌شود) و همیشه سمت سرور بررسی می‌شود.
"""
from django.db.models import Q

from .models import PublishStatus

EDITABLE_BY_NON_ADMIN = (PublishStatus.DRAFT, PublishStatus.REVIEW)


def is_admin(user):
    return bool(user and user.is_authenticated and user.is_active and getattr(user, "is_admin_role", False))


def has_dashboard_access(user):
    return bool(user and user.is_authenticated and getattr(user, "has_dashboard_access", False))


def head_group_ids(user):
    """شناسهٔ گروه‌هایی که کاربر سرگروه فعالشان است (یک Query، کش‌شده روی شیء user در همان درخواست)."""
    if not has_dashboard_access(user):
        return frozenset()
    cached = getattr(user, "_head_group_ids", None)
    if cached is None:
        from apps.educational_groups.models import GroupMember, MemberRole

        cached = frozenset(
            GroupMember.objects.filter(
                person__user_id=user.pk, role=MemberRole.HEAD, is_active=True, group__deleted_at__isnull=True
            ).values_list("group_id", flat=True)
        )
        user._head_group_ids = cached
    return cached


def can_create(user, module):
    return has_dashboard_access(user) and user.role in module.create_roles


def can_access_module(user, module):
    return has_dashboard_access(user) and user.role in module.visible_roles


def editable_queryset(user, module):
    """فقط رکوردهایی که این کاربر «اجازهٔ دیدن در داشبورد» دارد؛ پایهٔ جلوگیری از IDOR."""
    qs = module.model._default_manager.all()
    if hasattr(qs, "alive"):
        qs = qs.alive()
    if not can_access_module(user, module):
        return qs.none()
    if is_admin(user):
        return qs
    if module.scope == "content":
        cond = Q(created_by=user)
        ids = head_group_ids(user)
        if ids and hasattr(module.model, "groups"):
            cond |= Q(groups__in=ids)
        return qs.filter(cond).distinct()
    if module.scope == "group":
        return qs.filter(pk__in=head_group_ids(user))
    return qs.none()


def can_edit(user, module, obj):
    """فرض: obj از editable_queryset آمده است؛ اینجا فقط قاعدهٔ وضعیت."""
    if is_admin(user):
        return True
    if module.scope == "group":
        return True
    return obj.status in EDITABLE_BY_NON_ADMIN


def can_delete(user, module, obj):
    if is_admin(user):
        return True
    return module.scope == "content" and obj.created_by_id == user.pk and obj.status == PublishStatus.DRAFT


def can_change_status(user):
    """انتشار/بایگانی فقط مدیر."""
    return is_admin(user)
