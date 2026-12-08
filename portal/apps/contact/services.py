from apps.core.ratelimit import client_ip

from .models import ContactMessage


def create_message(form, request):
    """ثبت پیام تماس. اگر honeypot پر باشد، بی‌صدا نادیده گرفته می‌شود (ربات متوجه نشود)."""
    if form.is_bot:
        return None
    msg = form.save(commit=False)
    msg.ip_address = client_ip(request) if client_ip(request) != "unknown" else None
    msg.user_agent = request.META.get("HTTP_USER_AGENT", "")[:300]
    msg.save()
    return msg
