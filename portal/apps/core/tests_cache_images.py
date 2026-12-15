"""کلید کش صفحه‌های عمومی (فقط پارامترهای واقعی) و نسخه‌های کوچک تصویر شاخص."""
import io
import shutil
import tempfile

from django.core.cache import cache
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.template import Context, Template
from django.test import RequestFactory, TestCase, override_settings
from PIL import Image

from apps.core import images, trash
from apps.core.cache import allowed_query_params, cache_path_key
from apps.core.testing import BaseTestCase


def jpg(w=2000, h=1250):
    buf = io.BytesIO()
    Image.new("RGB", (w, h), (200, 30, 30)).save(buf, "JPEG")
    return buf.getvalue()


class CacheKeyTests(BaseTestCase):
    def key(self, qs, params=None):
        return cache_path_key(RequestFactory().get("/news/" + qs), params)

    def test_whitelist_covers_real_filter_fields(self):
        self.client.get("/news/")          # همهٔ فرم‌ها import شده‌اند
        names = allowed_query_params()
        for n in ("page", "sort", "q", "category", "stage", "course", "grade", "organization", "group", "date_from"):
            self.assertIn(n, names)

    def test_junk_params_do_not_change_key(self):
        clean, ok = self.key("?page=2&stage=x")
        junk, ok2 = self.key("?junk=1&page=2&utm_source=a&stage=x")
        self.assertEqual(clean, junk)
        self.assertTrue(ok)
        self.assertFalse(ok2)

    def test_real_params_change_key(self):
        self.assertNotEqual(self.key("?page=2")[0], self.key("?page=3")[0])
        self.assertNotEqual(self.key("?q=a")[0], self.key("")[0])

    def test_params_empty_means_no_params_at_all(self):
        self.assertEqual(self.key("?page=2&q=x", params=())[0], "/news/")

    def test_junk_urls_do_not_fill_cache_but_use_warm_clean_entry(self):
        self.news(1)
        self.assertEqual(self.client.get("/news/").status_code, 200)       # گرم‌کردن
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        with CaptureQueriesContext(connection) as warm:
            self.client.get("/news/?junk=1")
        self.assertEqual(len(warm), 0)                                      # از کشِ تمیز آمد
        cache.clear()
        self.assertEqual(self.client.get("/news/?junk=1").status_code, 200)
        with CaptureQueriesContext(connection) as cold:
            self.client.get("/news/?junk=2")
        self.assertGreater(len(cold), 0)                                    # چیزی ذخیره نشده بود

    def test_home_ignores_all_params(self):
        self.client.get("/")
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        with CaptureQueriesContext(connection) as c:
            self.client.get("/?page=5&q=zzz")
        self.assertEqual(len(c), 0)

    def test_filters_still_work_through_cache(self):
        a = self.news(1, title="نخست")
        r1 = self.client.get("/news/?q=نخست")
        r2 = self.client.get("/news/")
        self.assertContains(r1, "نخست")
        self.assertEqual(r2.status_code, 200)
        self.assertNotEqual(r1.content, b"")


class ImageVariantTests(TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.ov = override_settings(MEDIA_ROOT=self.tmp)
        self.ov.enable()
        self.addCleanup(self.ov.disable)
        cache.clear()

    def field(self, name="news/news/2026/12/a.jpg", data=None):
        saved = default_storage.save(name, ContentFile(data or jpg()))

        class F:
            storage = default_storage
        f = F()
        f.name = saved
        return f

    def test_variants_are_webp_smaller_and_keep_ratio(self):
        f = self.field()
        self.assertTrue(images.ensure_variants(f))
        for w in images.VARIANT_WIDTHS:
            with default_storage.open(images.variant_name(f.name, w)) as fh, Image.open(fh) as im:
                self.assertEqual(im.format, "WEBP")
                self.assertEqual(im.size, (w, round(1250 * w / 2000)))
        self.assertTrue(default_storage.exists(f.name))                    # اصل دست‌نخورده

    def test_never_upscales_small_images(self):
        f = self.field(data=jpg(300, 200))
        self.assertTrue(images.ensure_variants(f))
        with default_storage.open(images.variant_name(f.name, 1200)) as fh, Image.open(fh) as im:
            self.assertEqual(im.size, (300, 200))

    def test_broken_file_is_ignored_without_error(self):
        f = self.field(data=b"not an image")
        self.assertFalse(images.ensure_variants(f))

    def test_delete_variants_and_orphan_detection(self):
        f = self.field()
        images.ensure_variants(f)
        self.assertEqual(images.base_name_of_variant(images.variant_name(f.name, 400)), f.name)
        self.assertIsNone(images.base_name_of_variant(f.name))
        images.delete_variants(default_storage, f.name)
        for w in images.VARIANT_WIDTHS:
            self.assertFalse(default_storage.exists(images.variant_name(f.name, w)))

    def test_orphan_scan_skips_variants_of_used_files(self):
        from unittest import mock
        f = self.field()
        orphan = self.field("news/news/2026/12/orphan.jpg")
        images.ensure_variants(f)
        images.ensure_variants(orphan)
        with mock.patch.object(trash, "_referenced_media_names", return_value={f.name}):
            found = {rel for rel, _ in trash.find_orphan_media(min_age_hours=-1)}
        self.assertIn(orphan.name, found)
        self.assertIn(images.variant_name(orphan.name, 400), found)
        self.assertNotIn(f.name, found)
        for w in images.VARIANT_WIDTHS:
            self.assertNotIn(images.variant_name(f.name, w), found)

    def test_template_tag_empty_without_variants_and_filled_with(self):
        f = self.field()
        t = Template("{% load core_tags %}[{% cover_srcset f %}]")
        self.assertEqual(t.render(Context({"f": f})), "[]")
        images.ensure_variants(f)
        cache.clear()
        out = t.render(Context({"f": f}))
        self.assertIn("srcset=", out)
        self.assertIn("400w", out)
        self.assertIn("1200w", out)
        self.assertIn("sizes=", out)

    def test_saving_a_record_builds_variants_after_commit(self):
        from apps.core.testing import pub
        from apps.news.models import News, NewsCategory
        with self.captureOnCommitCallbacks(execute=True):
            n = News.objects.create(title="خبر", **pub())
            n.cover_image.save("x.jpg", ContentFile(jpg()), save=True)
        self.assertTrue(images.has_variants(default_storage, n.cover_image.name))
        old = n.cover_image.name
        with self.captureOnCommitCallbacks(execute=True):
            n.cover_image.save("y.jpg", ContentFile(jpg(1000, 600)), save=True)
        self.assertFalse(default_storage.exists(old))
        self.assertFalse(default_storage.exists(images.variant_name(old, 400)))   # با تعویض، نسخه‌های قدیمی هم رفتند
        self.assertTrue(default_storage.exists(images.variant_name(n.cover_image.name, 400)))
