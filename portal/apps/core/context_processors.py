from django.conf import settings


def site(request):
    """هویت سایت (فقط‌خواندنی) را به همهٔ قالب‌ها می‌دهد: {{ SITE.header.title }}"""
    return {"SITE": settings.SITE_CONFIG}
