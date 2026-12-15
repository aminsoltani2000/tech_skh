from django.conf import settings
from django.shortcuts import render

from apps.core.cache import public_cache
from apps.core.models import Banner, BannerPlacement, RelatedSystem, Visibility
from apps.core.selectors import get_static_page, site_stats
from apps.core.seo import keywords_for, site_jsonld


@public_cache(60, params=())
def home(request):
    """صفحهٔ اصلی؛ همهٔ بخش‌ها از selectorها و با تعداد ثابت Query."""
    from apps.news.selectors import featured_news, latest_news
    from apps.teacher_resources.selectors import latest_resources
    from apps.webinars.selectors import live_or_upcoming_webinars

    cfg = settings.SITE_CONFIG["home"]
    user = request.user
    systems = RelatedSystem.objects.filter(is_active=True, visibility=Visibility.PUBLIC).order_by("order")[:8]
    featured = list(featured_news(user)[: cfg["featured_news"]])
    featured_ids = {n.pk for n in featured}
    # «آخرین اخبار» تکرار «اخبار مهم» نباشد
    latest = [n for n in latest_news(user)[: cfg["latest_news"] + len(featured)] if n.pk not in featured_ids][: cfg["latest_news"]]
    ctx = {
        "banners": list(Banner.objects.active().filter(placement=BannerPlacement.HOME_HERO)[:5]),
        "featured_news": featured,
        "latest_news": latest,
        "upcoming_webinars": list(live_or_upcoming_webinars(user)[: cfg["upcoming_webinars"]]),
        "latest_resources": list(latest_resources(user)[: cfg["latest_resources"]]),
        "systems": list(systems),
        "stats": site_stats(user),
        "about_lead": (lambda p: p.lead if p and p.lead else settings.SITE_CONFIG["identity"]["description"])(get_static_page("about", user)),
        "seo": {"title": "", "description": settings.SITE_CONFIG["seo"]["default_description"],
                "robots": settings.SITE_CONFIG["seo"]["robots"],
                "canonical": request.build_absolute_uri("/"), "image": "", "og_type": "website",
                "keywords": keywords_for(), "jsonld": site_jsonld(request)},
    }
    return render(request, "core/home.html", ctx)
