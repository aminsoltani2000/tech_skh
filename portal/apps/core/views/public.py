"""
کلاس‌های پایهٔ Viewهای عمومی (فقط‌خواندنی، امن، بدون N+1).

هر ماژول فقط این‌ها را مشخص می‌کند: queryset پایه (از selectors)، فرم فیلتر، فیلدهای جستجو، مرتب‌سازی‌های مجاز.
"""
import logging
import re

from django.conf import settings
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.core.cache import cache
from django.db.models import Q
from django.http import Http404, HttpResponsePermanentRedirect
from django.views.generic import DetailView, ListView

from apps.core.forms import PublicFilterForm
from apps.core.models import SlugRedirect
from apps.core.ratelimit import client_ip
from apps.core.seo import article_jsonld, keywords_for
from apps.core.services import record_view

logger = logging.getLogger(__name__)
BOT_RE = re.compile(r"bot|crawl|spider|slurp|preview|monitor|facebookexternalhit|headless", re.I)


def pagination_size(key):
    p = settings.SITE_CONFIG["pagination"]
    return p.get(key, p["default"])


class SeoMixin:
    def get_seo(self, **extra):
        site = settings.SITE_CONFIG
        seo = {"title": "", "description": site["seo"].get("default_description", ""), "robots": site["seo"].get("robots", ""),
               "canonical": "", "image": "", "og_type": "website", "keywords": keywords_for(), "jsonld": None}
        seo.update(extra)
        return seo


class PublicListView(SeoMixin, ListView):
    template_name = "core/public/list.html"
    context_object_name = "items"
    page_title = ""
    pagination_key = "default"
    card_template = "core/public/_card.html"
    filter_form_class = PublicFilterForm
    filter_lookups = {}              # {نام فیلد فرم: lookup ORM}  (پیش‌فرض: همان نام)
    search_fields = ()
    sort_options = {"newest": ("-published_at", "-id")}   # همیشه با معیار دوم (id) برای ترتیب پایدار
    sort_labels = {"newest": "جدیدترین"}
    default_sort = "newest"
    max_search_terms = 5

    # ---- hooks ----
    def get_base_queryset(self):
        raise NotImplementedError

    def apply_custom_filters(self, qs, values):
        """فیلترهایی که با یک lookup ساده بیان نمی‌شوند (مثل وضعیت محاسبه‌شده). باید کلید مصرف‌شده را از values حذف کند."""
        return qs, values

    def search_extra(self, term):
        """Q اضافی برای جستجو (مثلاً نام مدرس) — بدون join تکراری."""
        return Q()

    # ---- منطق مشترک ----
    def get_filter_form(self):
        if not hasattr(self, "_filter_form"):
            choices = [(k, self.sort_labels.get(k, k)) for k in self.sort_options]
            self._filter_form = self.filter_form_class(self.request.GET, sort_choices=choices)
            self._values = self._filter_form.valid_values()
        return self._filter_form

    def get_queryset(self):
        qs = self.get_base_queryset()
        self.get_filter_form()
        values = dict(self._values)
        sort = values.pop("sort", self.default_sort)
        q = values.pop("q", "")
        qs, values = self.apply_custom_filters(qs, values)
        for name, value in values.items():
            qs = qs.filter(**{self.filter_lookups.get(name, name): value})
        qs = self.apply_search(qs, q)
        self.sort = sort if sort in self.sort_options else self.default_sort
        return qs.order_by(*self.sort_options[self.sort])

    def apply_search(self, qs, q):
        terms = [t for t in q.split() if len(t) >= 2][: self.max_search_terms]
        for term in terms:
            cond = Q()
            for f in self.search_fields:
                cond |= Q(**{f"{f}__icontains": term})
            cond |= self.search_extra(term)
            qs = qs.filter(cond)
        return qs

    def get_paginate_by(self, queryset):
        return pagination_size(self.pagination_key)

    def paginate_queryset(self, queryset, page_size):
        # get_page: شمارهٔ صفحهٔ نامعتبر/خارج از محدوده خطای ۵۰۰/۴۰۴ نمی‌دهد
        paginator = self.get_paginator(queryset, page_size)
        page = paginator.get_page(self.request.GET.get("page"))
        return paginator, page, page.object_list, page.has_other_pages()

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        form = self.get_filter_form()
        filtered = any(k != "sort" or v != self.default_sort for k, v in self._values.items())
        filters_count = sum(1 for k, v in self._values.items() if k != "sort" or v != self.default_sort)
        page = ctx["page_obj"].number
        canonical = self.request.build_absolute_uri(self.request.path) + (f"?page={page}" if page > 1 else "")
        seo = self.get_seo(title=self.page_title, canonical=canonical)
        if filtered:
            seo["robots"] = "noindex, follow"  # صفحات فیلترشده ایندکس نشوند (محتوای تکراری)
        ctx.update(page_title=self.page_title, filter_form=form, card_template=self.card_template, seo=seo,
                   has_filters=filtered, filters_count=filters_count)
        return ctx


class MembersOnlyMixin(LoginRequiredMixin):
    """ماژول‌های «فقط کاربران واردشده» (مثلاً گزارش‌ها)."""

    raise_exception = False


class ViewCountMixin:
    """شمارش بازدید صفحهٔ جزئیات (مشترک بین همهٔ DetailViewهای عمومی)."""

    record_views = True

    def count_view(self):
        """شمارش بازدید: بدون ربات، یک‌بار در ۳۰ دقیقه برای هر آی‌پی، و هرگز باعث خطای صفحه نمی‌شود."""
        if not (self.record_views and settings.SITE_CONFIG["features"].get("view_counter")):
            return
        ua = self.request.META.get("HTTP_USER_AGENT", "")
        if BOT_RE.search(ua):
            return
        key = f"viewed:{type(self.object).__name__}:{self.object.pk}:{client_ip(self.request)}"
        try:
            if cache.add(key, 1, 1800):
                record_view(self.object)
        except Exception:  # noqa: BLE001 — شمارنده نباید صفحه را خراب کند
            logger.exception("view counter failed")


class PublicDetailView(ViewCountMixin, SeoMixin, DetailView):
    template_name = "core/public/detail.html"
    context_object_name = "object"
    slug_url_kwarg = "slug"

    def get_queryset(self):
        raise NotImplementedError

    def get_related(self, obj):
        return {}

    def get(self, request, *args, **kwargs):
        try:
            self.object = self.get_object()
        except Http404:
            moved = self.old_slug_redirect()
            if moved:
                return moved
            raise
        self.count_view()
        ctx = self.get_context_data(object=self.object)
        return self.render_to_response(ctx)

    def old_slug_redirect(self):
        """اسلاگ قدیمی → ۳۰۱ به آدرس جدید (فقط اگر شیء برای این کاربر قابل‌دیدن باشد)."""
        slug = self.kwargs.get(self.slug_url_kwarg)
        if not slug:
            return None
        model = self.get_queryset().model
        ct = ContentType.objects.get_for_model(model, for_concrete_model=False)
        row = SlugRedirect.objects.filter(content_type=ct, old_slug=slug).only("object_id").first()
        if not row:
            return None
        obj = self.get_queryset().filter(pk=row.object_id).first()
        if obj is None:
            return None
        return HttpResponsePermanentRedirect(obj.get_absolute_url())

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        obj = self.object
        cover = getattr(obj, "cover_image", None)
        seo = self.get_seo(
            title=getattr(obj, "seo_title", str(obj)),
            description=getattr(obj, "seo_description", "") or "",
            canonical=self.request.build_absolute_uri(obj.get_absolute_url()),
            image=self.request.build_absolute_uri(cover.url) if cover else "",
            og_type="article",
            keywords=keywords_for(obj),
        )
        seo["jsonld"] = article_jsonld(
            obj, url=seo["canonical"], image=seo["image"], description=seo["description"] or ""
        )
        ctx.update(seo=seo, **self.get_related(obj))
        return ctx
