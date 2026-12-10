from django.contrib.sitemaps.views import sitemap
from django.http import HttpResponse
from django.urls import path
from django.views.decorators.cache import cache_page

from .sitemaps import build_sitemaps
from .views.downloads import attachment_download
from .views.home import home
from .views.pages import AboutView, StaticPageView
from .views.search import search

app_name = "core"


def robots(request):
    lines = [
        "User-agent: *",
        "Disallow: /dashboard/",
        "Disallow: /accounts/",
        "Disallow: /search/",
        "Disallow: /contact/",
        "Disallow: /files/",
        "Disallow: /certificates/",
        f"Sitemap: {request.build_absolute_uri('/sitemap.xml')}",
    ]
    return HttpResponse("\n".join(lines) + "\n", content_type="text/plain")


urlpatterns = [
    path("", home, name="home"),
    path("about/", AboutView.as_view(), name="about"),
    path("pages/<slug:slug>/", StaticPageView.as_view(), name="page"),
    path("search/", search, name="search"),
    path("files/<int:pk>/", attachment_download, name="download"),
    path("robots.txt", robots, name="robots"),
    path("sitemap.xml", cache_page(3600)(sitemap), {"sitemaps": build_sitemaps()}, name="sitemap"),
]
