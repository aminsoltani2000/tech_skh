from datetime import timedelta

from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.core.models import Attachment, AttachmentKind, MenuItem, Menu, PublishStatus, Visibility
from apps.core.sanitizer import sanitize_html
from apps.core.services import record_view
from apps.core.utils import upload_to_uuid
from apps.news.models import News


class SanitizerTests(TestCase):
    def test_strips_scripts_handlers_and_js_urls(self):
        dirty = '<script>alert(1)</script><p onclick="x()">متن</p><a href="javascript:alert(1)">لینک</a><img src=x onerror=alert(1)>'
        clean = sanitize_html(dirty)
        for bad in ("<script", "onclick", "javascript:", "onerror", "alert"):
            self.assertNotIn(bad, clean)
        self.assertIn("متن", clean)

    def test_links_get_rel_and_safe_tags_survive(self):
        clean = sanitize_html('<h2>تیتر</h2><a href="https://a.ir">x</a><table><tr><td colspan="2">y</td></tr></table>')
        self.assertIn('rel="noopener noreferrer nofollow"', clean)
        self.assertIn("<h2>", clean)
        self.assertIn('colspan="2"', clean)

    def test_body_is_sanitized_on_save(self):
        n = News.objects.create(title="t", body="<p>ok</p><script>x</script>")
        n.refresh_from_db()
        self.assertNotIn("script", n.body)


class SlugAndPublishTests(TestCase):
    def test_persian_title_gets_ascii_unique_slug(self):
        a = News.objects.create(title="اطلاعیه مهم")
        b = News.objects.create(title="اطلاعیه مهم")
        self.assertTrue(a.slug.isascii() and a.slug)
        self.assertEqual(b.slug, a.slug + "-2")

    def test_publish_sets_published_at(self):
        n = News.objects.create(title="x", status=PublishStatus.PUBLISHED)
        self.assertIsNotNone(n.published_at)
        self.assertIn(n, News.objects.published())

    def test_draft_and_scheduled_are_not_public(self):
        draft = News.objects.create(title="d")
        future = News.objects.create(
            title="f", status=PublishStatus.PUBLISHED, published_at=timezone.now() + timedelta(days=1)
        )
        pub = News.objects.published()
        self.assertNotIn(draft, pub)
        self.assertNotIn(future, pub)

    def test_visibility_by_role(self):
        mk = lambda t, v: News.objects.create(title=t, status=PublishStatus.PUBLISHED, visibility=v)
        pub, mem, priv = mk("p", Visibility.PUBLIC), mk("m", Visibility.MEMBERS), mk("v", Visibility.PRIVATE)
        viewer = User.objects.create_user("v", password="x" * 12)
        admin = User.objects.create_user("a", password="x" * 12, role=Role.ADMIN)
        titles = lambda u: set(News.objects.visible_to(u).values_list("title", flat=True))
        self.assertEqual(titles(AnonymousUser()), {"p"})
        self.assertEqual(titles(viewer), {"p", "m"})
        self.assertEqual(titles(admin), {"p", "m", "v"})

    def test_view_counter(self):
        n = News.objects.create(title="v")
        record_view(n)
        record_view(n)
        n.refresh_from_db()
        self.assertEqual(n.view_count, 2)


class AttachmentTests(TestCase):
    def setUp(self):
        self.news = News.objects.create(title="n")

    def _att(self, **kw):
        a = Attachment(content_object=self.news, **kw)
        return a

    def test_executable_extension_rejected(self):
        a = self._att(kind=AttachmentKind.FILE, file=SimpleUploadedFile("evil.exe", b"MZ"))
        with self.assertRaises(ValidationError):
            a.full_clean()

    def test_svg_rejected_as_image(self):
        a = self._att(kind=AttachmentKind.IMAGE, file=SimpleUploadedFile("x.svg", b"<svg onload=alert(1)>"))
        with self.assertRaises(ValidationError):
            a.full_clean()

    def test_pdf_ok_and_video_host_allowlist(self):
        self._att(kind=AttachmentKind.FILE, file=SimpleUploadedFile("a.pdf", b"%PDF-1.4\n%%EOF")).full_clean()
        bad = self._att(kind=AttachmentKind.VIDEO, external_url="https://evil.example/v.mp4")
        with self.assertRaises(ValidationError):
            bad.full_clean()
        self._att(kind=AttachmentKind.VIDEO, external_url="https://www.aparat.com/v/abc").full_clean()

    def test_upload_name_is_random(self):
        name = upload_to_uuid(self.news, "../../etc/passwd.PDF")
        self.assertTrue(name.startswith("news/news/"))
        self.assertTrue(name.endswith(".pdf"))
        self.assertNotIn("passwd", name)


class MenuTests(TestCase):
    def test_javascript_url_rejected(self):
        m = Menu.objects.create(key="main", name="m")
        item = MenuItem(menu=m, title="x", url="javascript:alert(1)")
        with self.assertRaises(ValidationError):
            item.full_clean()
        MenuItem(menu=m, title="ok", url="/news/").full_clean()


class UtilTests(TestCase):
    def test_jalali_conversion(self):
        from datetime import date
        from apps.core.jalali import format_jalali, gregorian_to_jalali
        self.assertEqual(gregorian_to_jalali(2026, 12, 4), (1405, 9, 13))
        self.assertEqual(gregorian_to_jalali(2025, 3, 21), (1404, 1, 1))
        self.assertEqual(format_jalali(date(2025, 3, 21)), "۱ فروردین ۱۴۰۴")

    def test_slugify_fa_is_ascii(self):
        from apps.core.utils import slugify_fa
        for text in ("اخبار مهم", "ریاضی ۱۴۰۵", "ي ك"):
            s = slugify_fa(text)
            self.assertTrue(s and s.isascii(), (text, s))

    def test_ratelimit_trusts_remote_addr_not_spoofed_header(self):
        from django.test import RequestFactory
        from apps.core.ratelimit import client_ip
        req = RequestFactory().get("/", REMOTE_ADDR="1.2.3.4", HTTP_X_FORWARDED_FOR="6.6.6.6")
        self.assertEqual(client_ip(req), "1.2.3.4")


import shutil
import tempfile

from django.core.management import call_command
from django.test import override_settings


@override_settings(MEDIA_ROOT=tempfile.mkdtemp(prefix="demo-media-"))
class DemoSeedTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        from django.conf import settings
        shutil.rmtree(settings.MEDIA_ROOT, ignore_errors=True)
        super().tearDownClass()

    def test_demo_data_idempotent_and_home_shows_it(self):
        from django.core.cache import cache
        from apps.webinars.models import Webinar

        call_command("seed_demo_data", "--force", verbosity=0)
        call_command("seed_demo_data", "--force", verbosity=0)  # دوباره: تکراری نمی‌سازد
        self.assertEqual(News.objects.filter(slug__startswith="demo-").count(), 14)
        self.assertEqual(Webinar.objects.filter(slug__startswith="demo-").count(), 7)
        cache.clear()
        html = self.client.get("/").content.decode()
        for expected in ("فراخوان شرکت در جشنوارهٔ فناوری", "آشنایی با هوش مصنوعی مولد", "سامانهٔ ارزیابی دبیران"):
            self.assertIn(expected, html)
        self.assertNotIn("آزمایشگاه مجازی فیزیک", html)  # وبینار لغوشده در «پیش‌رو» نیست
        self.assertEqual(self.client.get("/reports/").status_code, 302)  # گزارش فقط اعضا

    def test_clear_removes_demo_data(self):
        call_command("seed_demo_data", "--force", verbosity=0)
        call_command("seed_demo_data", "--clear", "--force", verbosity=0)
        self.assertFalse(News.objects.filter(slug__startswith="demo-").exists())
        self.assertFalse(User.objects.filter(username__startswith="demo_").exists())

    def test_refuses_outside_debug_without_force(self):
        from django.core.management.base import CommandError
        with self.assertRaises(CommandError):
            call_command("seed_demo_data", verbosity=0)
