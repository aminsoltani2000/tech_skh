from django.contrib.sitemaps import Sitemap

from apps.core.models import Visibility


class PublicSitemap(Sitemap):
    """فقط محتوای منتشرشدهٔ «عمومی». محتوای ویژهٔ اعضا/مدیران هرگز در نقشهٔ سایت نمی‌آید."""

    changefreq = "weekly"
    priority = 0.6
    limit = 1000
    model = None

    def items(self):
        return self.model.objects.published().filter(visibility=Visibility.PUBLIC).order_by("-published_at", "id")

    def lastmod(self, obj):
        return obj.updated_at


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

    return {m.__name__.lower(): make(m) for m in (News, Webinar, TeacherResource, EducationalContent, Festival, Group, Organization)}
