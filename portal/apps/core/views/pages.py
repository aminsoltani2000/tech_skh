from django.conf import settings
from django.http import Http404
from django.shortcuts import render
from django.utils.decorators import method_decorator
from django.views.generic import TemplateView

from apps.core.cache import public_cache
from apps.core.selectors import get_static_page, site_stats
from apps.core.views.public import SeoMixin


@method_decorator(public_cache(300, params=()), name="dispatch")
class AboutView(SeoMixin, TemplateView):
    """/about/ — متن از «صفحهٔ ثابت about» (قابل‌ویرایش در داشبورد)؛ در نبودش از site_config."""

    template_name = "core/about.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        user = self.request.user
        page = get_static_page("about", user)
        ident = settings.SITE_CONFIG["identity"]
        ctx.update(
            page=page,
            title=page.title if page else "درباره ما",
            lead=(page.lead if page and page.lead else ident["description"]),
            stats=site_stats(user),
            seo=self.get_seo(
                title="درباره ما",
                description=(page.meta_description if page and page.meta_description else ident["description"]),
                canonical=self.request.build_absolute_uri(self.request.path),
            ),
        )
        return ctx


@method_decorator(public_cache(300, params=()), name="dispatch")
class StaticPageView(SeoMixin, TemplateView):
    template_name = "core/page.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        slug = self.kwargs["slug"]
        page = get_static_page(slug, self.request.user)
        if page is None or slug == "about":
            raise Http404
        ctx.update(page=page, seo=self.get_seo(title=page.title, description=page.meta_description,
                                               canonical=self.request.build_absolute_uri(page.get_absolute_url())))
        return ctx
