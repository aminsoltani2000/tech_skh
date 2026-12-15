"""تست‌های سئو: نقشهٔ سایت، کلمات کلیدی، Open Graph / Twitter، JSON-LD و ثابت‌ماندن تعداد Query."""
import json
import re
import tempfile

from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext

from apps.core.models import PublishStatus, StaticPage, Tag, Visibility
from apps.core.seo import article_jsonld, keywords_for, site_jsonld
from apps.core.templatetags.core_tags import ld_json
from apps.core.testing import BaseTestCase, pub


def _jsonld_blocks(html):
    return [json.loads(m) for m in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)]


class SitemapCoverageTests(BaseTestCase):
    def xml(self):
        return self.client.get("/sitemap.xml").content.decode()

    def test_home_and_public_lists_are_listed(self):
        xml = self.xml()
        for path in ("/news/", "/webinars/", "/teacher-resources/", "/educational-content/", "/festivals/",
                     "/question-bank/", "/organizations/", "/organizations/educational-groups/"):
            with self.subTest(path=path):
                self.assertIn(f"{path}</loc>", xml)
        self.assertRegex(xml, r"<loc>https?://[^/<]+/</loc>")  # خود صفحهٔ اصلی

    def test_login_only_and_private_areas_not_listed(self):
        xml = self.xml()
        for path in ("/reports/", "/dashboard/", "/accounts/", "/search/", "/contact/"):
            self.assertNotIn(f"{path}</loc>", xml)

    def test_static_pages_listed_only_when_public_and_published(self):
        StaticPage.objects.create(slug="rules", title="قوانین", **pub())
        StaticPage.objects.create(slug="about", title="درباره ما", **pub())
        StaticPage.objects.create(slug="secret-members", title="s", visibility=Visibility.MEMBERS, **pub())
        StaticPage.objects.create(slug="draft-page", title="d", status=PublishStatus.DRAFT, published_at=None)
        xml = self.xml()
        self.assertIn("/pages/rules/</loc>", xml)
        self.assertIn("/about/</loc>", xml)
        self.assertNotIn("secret-members", xml)
        self.assertNotIn("draft-page", xml)

    def test_limit_not_truncated_at_one_thousand(self):
        from apps.core.sitemaps import PublicSitemap
        self.assertGreaterEqual(PublicSitemap.limit, 5000)

    def test_sitemap_does_not_load_heavy_columns(self):
        n = self.news(1, body="<p>متن بسیار طولانی</p>")
        from apps.core.sitemaps import build_sitemaps
        obj = next(iter(build_sitemaps()["news"]().items()))
        self.assertEqual(obj.pk, n.pk)
        self.assertIn("body", obj.get_deferred_fields())

    def test_sitemap_query_count_is_constant(self):
        # جدول خالی کوئریِ فهرست را اجرا نمی‌کند؛ پس مبنا باید با «حداقل یک ردیف در هر بخش» سنجیده شود
        # (وگرنه تفاوتِ ۹ و ۱۱ کوئری دیده می‌شود که N+1 نیست).
        self.news(100)
        self.webinar(100)
        self.client.get("/sitemap.xml")
        from django.core.cache import cache
        cache.clear()
        with CaptureQueriesContext(connection) as a:
            self.client.get("/sitemap.xml")
        for i in range(10):
            self.news(i)
            self.webinar(i)
        cache.clear()
        with CaptureQueriesContext(connection) as b:
            self.client.get("/sitemap.xml")
        self.assertEqual(len(a), len(b))


class MetaTagTests(BaseTestCase):
    def test_default_keywords_and_og_on_home(self):
        html = self.client.get("/").content.decode()
        self.assertIn('<meta name="keywords"', html)
        self.assertIn("خراسان جنوبی", html)
        self.assertIn('property="og:description"', html)
        self.assertIn('property="og:url"', html)
        self.assertIn('name="twitter:card"', html)

    def test_detail_keywords_use_tags_and_defaults(self):
        n = self.news(1)
        n.tags.add(Tag.objects.create(name="هوش مصنوعی"), Tag.objects.create(name="سواد رسانه‌ای"))
        html = self.client.get(n.get_absolute_url()).content.decode()
        content = re.search(r'<meta name="keywords" content="([^"]*)"', html).group(1)
        self.assertIn("هوش مصنوعی", content)
        self.assertIn("سواد رسانه‌ای", content)
        self.assertIn("وبینار", content)  # پیش‌فرض سایت هم می‌ماند

    def test_og_image_uses_cover_and_card_type(self):
        from django.core.files.base import ContentFile
        with tempfile.TemporaryDirectory() as tmp, override_settings(MEDIA_ROOT=tmp):
            n = self.news(1)
            n.cover_image.save("c.jpg", ContentFile(b"x"), save=True)
            html = self.client.get(n.get_absolute_url()).content.decode()
        self.assertRegex(html, r'property="og:image" content="https?://[^"]+')
        self.assertIn('name="twitter:card" content="summary_large_image"', html)

    def test_og_canonical_matches_link_canonical(self):
        n = self.news(1)
        html = self.client.get(n.get_absolute_url()).content.decode()
        canon = re.search(r'rel="canonical" href="([^"]+)"', html).group(1)
        self.assertIn(f'property="og:url" content="{canon}"', html)

    def test_filtered_list_stays_noindex(self):
        self.news(1)
        html = self.client.get("/news/?q=خبر").content.decode()
        self.assertIn("noindex", html)


class KeywordHelperTests(BaseTestCase):
    def test_keywords_unique_limited_and_no_query(self):
        n = self.news(1)
        n.tags.add(Tag.objects.create(name="آموزش‌وپرورش"))  # هم‌نام یکی از پیش‌فرض‌ها
        from apps.news.models import News
        obj = News.objects.prefetch_related("tags").get(pk=n.pk)
        with CaptureQueriesContext(connection) as ctx:
            kws = keywords_for(obj)
        self.assertEqual(len(ctx), 0)
        self.assertEqual(len(kws), len(set(kws)))
        self.assertLessEqual(len(kws), 12)

    def test_unprefetched_tags_do_not_cause_queries(self):
        n = self.news(1)
        with CaptureQueriesContext(connection) as ctx:
            keywords_for(n)
        self.assertEqual(len(ctx), 0)

    def test_keywords_for_none_returns_defaults(self):
        self.assertIn("وبینار", keywords_for())


class JsonLdTests(BaseTestCase):
    def test_home_has_organization_and_website(self):
        blocks = _jsonld_blocks(self.client.get("/").content.decode())
        self.assertEqual(len(blocks), 1)
        types = {g["@type"] for g in blocks[0]["@graph"]}
        self.assertEqual(types, {"Organization", "WebSite"})

    def test_news_detail_is_news_article(self):
        n = self.news(1, summary="خلاصهٔ خبر")
        data = _jsonld_blocks(self.client.get(n.get_absolute_url()).content.decode())[0]
        self.assertEqual(data["@type"], "NewsArticle")
        self.assertEqual(data["headline"], n.title)
        self.assertEqual(data["description"], "خلاصهٔ خبر")
        self.assertTrue(data["mainEntityOfPage"].endswith(n.get_absolute_url()))
        self.assertIn("datePublished", data)

    def test_other_content_is_plain_article(self):
        r = self.resource(1)
        data = _jsonld_blocks(self.client.get(r.get_absolute_url()).content.decode())[0]
        self.assertEqual(data["@type"], "Article")

    def test_no_jsonld_for_objects_without_title(self):
        self.assertIsNone(article_jsonld(self.group_a, url="http://x/"))

    def test_list_and_search_have_no_jsonld(self):
        self.assertEqual(_jsonld_blocks(self.client.get("/news/").content.decode()), [])

    def test_script_cannot_be_broken_out_of(self):
        n = self.news(1, title="</script><script>alert(1)</script>")
        html = self.client.get(n.get_absolute_url()).content.decode()
        self.assertNotIn("</script><script>alert(1)", html)
        data = _jsonld_blocks(html)[0]
        self.assertEqual(data["headline"], "</script><script>alert(1)</script>")

    def test_ld_json_filter_escapes_and_handles_empty(self):
        self.assertEqual(ld_json(None), "")
        out = ld_json({"a": "<b>&</b>"})
        self.assertNotIn("<b>", out)
        self.assertNotIn("&", out)

    def test_site_jsonld_uses_request_host_not_placeholder(self):
        from django.test import RequestFactory
        dumped = json.dumps(site_jsonld(RequestFactory().get("/")))
        self.assertIn("testserver", dumped)
        self.assertNotIn("[your-domain]", dumped)


class SeoQueryCountTests(BaseTestCase):
    def test_news_detail_query_count_unchanged_by_tags(self):
        n = self.news(1)
        self.client.get(n.get_absolute_url())  # گرم‌کردن (کش منو، شمارندهٔ بازدید)
        with CaptureQueriesContext(connection) as a:
            self.client.get(n.get_absolute_url())
        for i in range(8):
            n.tags.add(Tag.objects.create(name=f"برچسب {i}"))
        self.client.get(n.get_absolute_url())  # ذخیرهٔ برچسب نسخهٔ کش را عوض می‌کند؛ دوباره گرم می‌کنیم
        with CaptureQueriesContext(connection) as b:
            self.client.get(n.get_absolute_url())
        self.assertEqual(len(a), len(b))
