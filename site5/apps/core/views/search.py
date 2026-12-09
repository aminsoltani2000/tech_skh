from django import forms
from django.conf import settings
from django.db.models import Q
from django.http import Http404
from django.shortcuts import render

from apps.core.ratelimit import ratelimit
from apps.core.utils import normalize_fa


class SearchForm(forms.Form):
    q = forms.CharField(max_length=100, min_length=2)


@ratelimit("search", 60, 60, methods=("GET",))
def search(request):
    """جستجوی سراسری: ۴ Query ثابت (هر ماژول حداکثر N نتیجه)."""
    if not settings.SITE_CONFIG["features"].get("search"):
        raise Http404
    from apps.educational_content.selectors import public_content_list
    from apps.news.selectors import public_news_list
    from apps.teacher_resources.selectors import public_resource_list
    from apps.webinars.selectors import public_webinar_list

    form = SearchForm(request.GET)
    results, q = {}, ""
    if form.is_valid():
        q = normalize_fa(form.cleaned_data["q"])
        limit = settings.SITE_CONFIG["pagination"]["search"]
        cond = Q(title__icontains=q) | Q(summary__icontains=q)
        user = request.user
        results = {
            "اخبار": public_news_list(user).filter(cond)[:limit],
            "وبینارها": public_webinar_list(user).filter(cond)[:limit],
            "آموزش معلمان": public_resource_list(user).filter(cond)[:limit],
            "محتوای آموزشی": public_content_list(user).filter(cond)[:limit],
        }
        results = {k: list(v) for k, v in results.items()}
    seo = {"title": "جستجو", "description": "", "robots": "noindex, follow", "canonical": "", "image": "", "og_type": "website"}
    return render(request, "core/search.html", {"form": form, "q": q, "results": results, "seo": seo})
