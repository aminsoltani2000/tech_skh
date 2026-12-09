"""
مجوزهای سطح شیء (Object-Level) برای داشبورد.

  مدیر سایت  : همه‌چیز
  همکار پنل  : فقط بخش‌هایی که مدیر برایش تیک زده (User.module_perms).
               محتوای ساخت خودش را می‌بیند؛ تا قبل از انتشار ویرایش می‌کند (اگر «انتشار مستقیم» نداشته باشد).
               هیچ محدودیتی بین گروه‌های درسی نیست: هر همکار محتوا را با نام گروه خودش ثبت می‌کند.
  بیننده     : بدون حساب؛ فقط صفحه‌های عمومی. (حساب «فقط ورود» قدیمی هیچ دسترسی داشبوردی ندارد.)

قاعدهٔ طلایی: دسترسی نداشتن = ۴۰۴ (وجود رکورد فاش نمی‌شود) و همیشه سمت سرور بررسی می‌شود.
"""
from .models import PublishStatus

EDITABLE_BY_NON_ADMIN = (PublishStatus.DRAFT, PublishStatus.REVIEW)


def is_admin(user):
    return bool(user and user.is_authenticated and user.is_active and getattr(user, "is_admin_role", False))


def has_dashboard_access(user):
    return bool(user and user.is_authenticated and getattr(user, "has_dashboard_access", False))


def can_access_module(user, module):
    """مدیر: همهٔ بخش‌ها. همکار: فقط بخش غیرمدیریتیِ تیک‌خورده."""
    if not has_dashboard_access(user):
        return False
    if is_admin(user):
        return True
    return module.assignable and user.can_use_module(module.key)


def can_create(user, module):
    # بخش گروه‌های درسی ساخت ندارد مگر برای مدیر (گروه را مدیر تعریف می‌کند؛ همکار فقط معرفی را ویرایش می‌کند)
    if module.scope == "group":
        return is_admin(user)
    return can_access_module(user, module)


def can_change_status(user):
    """انتشار/بایگانی: مدیر، یا همکاری که «انتشار مستقیم» دارد."""
    return is_admin(user) or bool(
        has_dashboard_access(user) and getattr(user, "is_staff_role", False) and user.can_publish
    )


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
        return qs.filter(created_by=user)
    if module.scope == "group":
        return qs  # بدون محدودیت بین گروه‌ها (تصمیم مدیر)
    return qs.none()


def can_edit(user, module, obj):
    """فرض: obj از editable_queryset آمده است؛ اینجا فقط قاعدهٔ وضعیت."""
    if is_admin(user) or module.scope == "group" or can_change_status(user):
        return True
    return obj.status in EDITABLE_BY_NON_ADMIN


def can_delete(user, module, obj):
    if is_admin(user):
        return True
    return module.scope == "content" and obj.created_by_id == user.pk and obj.status == PublishStatus.DRAFT
