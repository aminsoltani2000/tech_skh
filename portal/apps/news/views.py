from django.utils.decorators import method_decorator

from apps.core.cache import public_cache
from apps.core.forms import UNIT_LOOKUPS
from apps.core.views.public import PublicDetailView, PublicListView

from .forms import NewsFilterForm
from .selectors import news_detail_queryset, public_news_list, related_news


@method_decorator(public_cache(120), name="dispatch")
class NewsListView(PublicListView):
    page_title = "اخبار و رویدادها"
    pagination_key = "news"
    filter_form_class = NewsFilterForm
    filter_lookups = {**UNIT_LOOKUPS, "date_from": "published_at__date__gte", "date_to": "published_at__date__lte"}
    search_fields = ("title", "summary", "body")
    sort_options = {
        "newest": ("-is_pinned", "-published_at", "-id"),
        "oldest": ("published_at", "id"),
        "popular": ("-view_count", "-id"),
    }
    sort_labels = {"newest": "جدیدترین", "oldest": "قدیمی‌ترین", "popular": "پربازدیدترین"}
    card_template = "news/_card.html"

    def get_base_queryset(self):
        return public_news_list(self.request.user)


class NewsDetailView(PublicDetailView):
    template_name = "news/detail.html"

    def get_queryset(self):
        return news_detail_queryset(self.request.user)

    def get_related(self, obj):
        return {"related_items": list(related_news(obj, self.request.user))}
