from django.contrib.sitemaps import Sitemap
from django.urls import reverse

from apps.core.models import Visibility

# ستون‌های سنگین که برای ساخت نقشهٔ سایت لازم نیستند (فقط اگر روی مدل وجود داشته باشند حذف می‌شوند)
_HEAVY_FIELDS = ("body", "description", "summary", "text", "answer", "lead")


def _light(qs):
    names = {f.name for f in qs.model._meta.concrete_fields}
    return qs.defer(*[f for f in _HEAVY_FIELDS if f in names])


class PublicSitemap(Sitemap):
    """فقط محتوای منتشرشدهٔ «عمومی». محتوای ویژهٔ اعضا/مدیران هرگز در نقشهٔ سایت نمی‌آید."""

    changefreq = "weekly"
    priority = 0.6
    # سقف پروتکل نقشهٔ سایت ۵۰٬۰۰۰ نشانی است. نمای ساده‌ی sitemap فقط صفحهٔ اول هر بخش را می‌دهد؛
    # با سقف ۱۰۰۰ بعد از هزارمین خبر/وبینار، بقیه بی‌صدا از نقشه حذف می‌شدند.
    limit = 50000
    model = None

    def items(self):
        qs = self.model.objects.published().filter(visibility=Visibility.PUBLIC).order_by("-published_at", "id")
        return _light(qs)

    def lastmod(self, obj):
        return obj.updated_at


class StaticPageSitemap(PublicSitemap):
    """صفحه‌های ثابت (درباره ما، قوانین و ...)."""

    priority = 0.4

    def items(self):
        from apps.core.models import StaticPage

        return _light(StaticPage.objects.published().filter(visibility=Visibility.PUBLIC).order_by("slug"))


class StaticViewSitemap(Sitemap):
    """صفحهٔ اصلی و فهرست‌های عمومی (صفحه‌هایی که خودشان شیء ندارند)."""

    changefreq = "daily"

    _NAMES = (
        "core:home", "news:list", "webinars:list", "teacher_resources:list", "educational_content:list",
        "festivals:list", "question_bank:list", "organizations:index", "organizations:secretariat_list",
        "organizations:quality_group_list", "educational_groups:list",
    )

    def items(self):
        return list(self._NAMES)

    def location(self, item):
        return reverse(item)

    def priority(self, item):  # صفحهٔ اصلی مهم‌ترین است
        return 1.0 if item == "core:home" else 0.8


def build_sitemaps():
    from apps.educational_content.models import EducationalContent
    from apps.educational_groups.models import Group
    from apps.festivals.models import Festival
    from apps.news.models import News
    from apps.organizations.models import Organization
    from apps.teacher_resources.models import TeacherResource
    from apps.webinars.models import Webinar

    def make(m):
        return type(f"{m.__name__}Sitemap", (PublicSitemap,), {"model": m})

    maps = {"pages": StaticViewSitemap, "staticpage": StaticPageSitemap}
    maps.update({m.__name__.lower(): make(m) for m in (News, Webinar, TeacherResource, EducationalContent, Festival, Group, Organization)})
    return maps
