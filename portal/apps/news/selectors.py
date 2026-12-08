from apps.core.selectors import content_detail, content_list

from .models import News


def public_news_list(user):
    return content_list(News.objects.visible_to(user).select_related("category"))


def featured_news(user):
    return public_news_list(user).filter(is_featured=True).order_by("-published_at", "-id")


def latest_news(user):
    return public_news_list(user).order_by("-is_pinned", "-published_at", "-id")


def news_detail_queryset(user):
    return content_detail(News.objects.visible_to(user).select_related("category")).prefetch_related(
        "organizations", "groups"
    )


def related_news(news, user, limit=4):
    qs = public_news_list(user).exclude(pk=news.pk)
    if news.category_id:
        qs = qs.filter(category_id=news.category_id)
    return qs.order_by("-published_at", "-id")[:limit]
