from django import template

from .. import permissions

register = template.Library()


@register.simple_tag(takes_context=True)
def cert_allowed(context):
    """آیا کاربر فعلی به بخش گواهی‌ها دسترسی دارد (برای نمایش لینک منو)."""
    user = getattr(context.get("request"), "user", None)
    return bool(user and user.is_authenticated and permissions.can_use(user))
