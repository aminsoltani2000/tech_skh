"""
مجوزهای بخش گواهی‌ها (روی سیستم تیک‌خورِ نقش‌ها).

  مدیر سایت  : همه‌چیز؛ پروژه‌ها (با افراد و گواهی‌ها)، قالب‌ها و امضاکننده‌های همهٔ همکاران را می‌بیند،
               ویرایش، حذف و ابطال می‌کند و دسترسی‌ها را (در فرم کاربر) تنظیم می‌کند.
  همکار پنل  : فقط اگر مدیر در فرم کاربر «گواهی و تقدیرنامه» را تیک زده باشد. پروژه‌ها، قالب‌ها و
               امضاکننده‌های خودش را می‌سازد/می‌بیند/ویرایش و حذف می‌کند. به کار دیگران هیچ دسترسی ندارد
               (نه دیدن، نه ویرایش، نه حذف) و هر آدرس/شناسهٔ دیگران ۴۰۴ می‌دهد.
  بقیه       : ۴۰۳  (صفحهٔ عمومی استعلام QR نیاز به ورود ندارد و در views.py است.)
"""
from apps.core import permissions as core_perms

from .models import CertProject, CertTemplate, ProjectStatus, Signer

PERM_KEY = "certificates"


def is_admin(user) -> bool:
    return core_perms.is_admin(user)


def can_use(user) -> bool:
    """مجاز به ورود به بخش گواهی‌ها در داشبورد: مدیر، یا همکار پنلِ دارای تیک «گواهی و تقدیرنامه»."""
    if not user or not user.is_authenticated or not core_perms.has_dashboard_access(user):
        return False
    if core_perms.is_admin(user):
        return True
    return bool(user.can_use_module(PERM_KEY))


def templates_for(user):
    """مدیر: همهٔ قالب‌ها (حتی غیرفعال). همکار: فقط قالب‌های خودش."""
    qs = CertTemplate.objects.all()
    return qs if is_admin(user) else qs.filter(created_by_id=user.pk)


def signers_for(user):
    """مدیر: همهٔ امضاکننده‌ها. همکار: فقط امضاکننده‌های خودش."""
    qs = Signer.objects.all()
    return qs if is_admin(user) else qs.filter(created_by_id=user.pk)


def can_edit_template(user, tpl) -> bool:
    return is_admin(user) or tpl.created_by_id == user.pk


def can_edit_signer(user, signer) -> bool:
    return is_admin(user) or signer.created_by_id == user.pk


def projects_for(user):
    """مدیر: همهٔ پروژه‌ها. همکار: فقط پروژه‌های خودش. (پایهٔ جلوگیری از IDOR در همهٔ ویوها)"""
    qs = CertProject.objects.all()
    return qs if is_admin(user) else qs.filter(owner_id=user.pk)


def can_edit_project(user, project) -> bool:
    return is_admin(user) or project.owner_id == user.pk


def template_is_locked(tpl) -> bool:
    """قالبِ در استفادهٔ پروژهٔ فعال قفل است؛ برای تغییر، کپی بگیرید یا پروژه را غیرفعال کنید."""
    return tpl.projects.filter(status=ProjectStatus.ACTIVE).exists()
