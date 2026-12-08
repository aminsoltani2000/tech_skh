"""ویدئو/صوت درون صفحه، ویرایشگر متن غنی و انتخابگر تاریخ شمسی در فرم‌ها."""
import tempfile
from datetime import datetime
from zoneinfo import ZoneInfo

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, override_settings

from apps.core.embeds import video_embed_url
from apps.core.models import Attachment, AttachmentKind
from apps.core.testing import BaseTestCase, mgmt
from apps.core.widgets import JalaliDateInput, JalaliDateTimeInput, RichTextWidget
from apps.news.models import News


class EmbedUrlTests(SimpleTestCase):
    def test_known_providers(self):
        ap = "https://www.aparat.com/video/video/embed/videohash/{}/vt/frame"
        cases = {
            "https://www.aparat.com/v/AbCdE12": ap.format("AbCdE12"),
            "https://aparat.com/v/xYz12/عنوان-ویدئو": ap.format("xYz12"),
            "https://www.aparat.com/video/video/embed/videohash/AbCdE12/vt/frame": ap.format("AbCdE12"),
            "https://youtu.be/dQw4w9WgXcQ": "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ",
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=5": "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ",
            "https://vimeo.com/123456789": "https://player.vimeo.com/video/123456789",
        }
        for src, want in cases.items():
            self.assertEqual(video_embed_url(src), want, src)

    def test_rejects_unknown_and_tricky(self):
        for bad in (
            "", None, "javascript:alert(1)", "https://evil.com/v/abcde", "https://aparat.com.evil.com/v/abcde",
            "https://www.aparat.com/v/a\"onload=x", "https://www.aparat.com/", "https://www.youtube.com/@channel",
            "https://www.youtube.com/watch?v=short", "https://vimeo.com/channels/staffpicks", "ftp://aparat.com/v/abcde",
        ):
            self.assertIsNone(video_embed_url(bad), bad)


class AttachmentVideoTests(BaseTestCase):
    def test_video_link_must_be_recognisable(self):
        ok = Attachment(kind=AttachmentKind.VIDEO, external_url="https://www.aparat.com/v/AbCdE12")
        ok.clean()
        for url in ("https://www.youtube.com/@channel", "https://example.com/v/abcde"):
            with self.assertRaises(ValidationError, msg=url):
                Attachment(kind=AttachmentKind.VIDEO, external_url=url).clean()

    def test_detail_page_embeds_aparat_and_plays_uploaded_file(self):
        with tempfile.TemporaryDirectory() as tmp, override_settings(MEDIA_ROOT=tmp):
            c = self.content(1)
            Attachment.objects.create(content_object=c, kind=AttachmentKind.VIDEO, title="درس اول",
                                      external_url="https://www.aparat.com/v/AbCdE12")
            Attachment.objects.create(content_object=c, kind=AttachmentKind.VIDEO, title="فایل مستقیم",
                                      file=SimpleUploadedFile("lesson.mp4", b"\x00\x00\x00 ftypmp42"))
            Attachment.objects.create(content_object=c, kind=AttachmentKind.AUDIO, title="پادکست",
                                      file=SimpleUploadedFile("pod.mp3", b"ID3"))
            Attachment.objects.create(content_object=c, kind=AttachmentKind.FILE, title="جزوه",
                                      file=SimpleUploadedFile("note.pdf", b"%PDF-1.4"))
            html = self.client.get(c.get_absolute_url()).content.decode()
        self.assertIn('<iframe src="https://www.aparat.com/video/video/embed/videohash/AbCdE12/vt/frame"', html)
        self.assertIn("sandbox=", html)
        self.assertIn("<video controls", html)
        self.assertIn("<audio controls", html)
        self.assertIn("جزوه", html)  # فایل‌های عادی همچنان فهرست دریافت‌اند
        self.assertEqual(html.count("<iframe"), 1)

    def test_private_attachment_not_shown(self):
        c = self.content(2)
        Attachment.objects.create(content_object=c, kind=AttachmentKind.VIDEO, title="مخفی", is_public=False,
                                  external_url="https://www.aparat.com/v/Hidden123")
        self.assertNotContains(self.client.get(c.get_absolute_url()), "Hidden123")


class WidgetTests(BaseTestCase):
    def test_richtext_field_uses_editor_widget(self):
        from apps.news.forms import NewsForm

        form = NewsForm(user=self.admin)
        self.assertIsInstance(form.fields["body"].widget, RichTextWidget)
        self.assertIn("data-rte", str(form["body"]))

    def test_date_fields_use_jalali_widgets(self):
        from apps.webinars.forms import WebinarForm

        form = WebinarForm(user=self.admin)
        self.assertIsInstance(form.fields["starts_at"].widget, JalaliDateTimeInput)
        self.assertIsInstance(form.fields["published_at"].widget, JalaliDateTimeInput)
        self.assertIn('data-jalali="datetime"', str(form["starts_at"]))
        self.assertIsInstance(JalaliDateInput().render("d", None), str)
        self.assertIn('data-jalali="date"', JalaliDateInput().render("d", None))

    def test_dashboard_page_loads_assets_once(self):
        self.login(self.admin)
        html = self.client.get("/dashboard/question-bank/create/").content.decode()
        for js in ("rte.js", "jalali-core.js", "jalali-picker.js"):
            self.assertEqual(html.count(f"/static/js/{js}"), 1, js)
        self.assertIn("formset-add.js", html)

    def test_datetime_roundtrip_in_tehran_time(self):
        self.login(self.admin)
        data = {
            "title": "خبر زمان‌دار", "subtitle": "", "slug": "timed-news", "summary": "", "body": "<p>x</p>",
            "cover_alt": "", "priority": "normal", "status": "published", "visibility": "public",
            "published_at": "2026-12-21T10:30", "meta_title": "", "meta_description": "", **mgmt("attachments"),
        }
        r = self.client.post("/dashboard/news/create/", data)
        self.assertEqual(r.status_code, 302, getattr(r, "context", None) and r.context["form"].errors)
        n = News.objects.get(slug="timed-news")
        self.assertEqual(n.published_at, datetime(2026, 12, 21, 10, 30, tzinfo=ZoneInfo("Asia/Tehran")))
        # و همان مقدار دوباره در فرم ویرایش نشان داده می‌شود
        html = self.client.get(f"/dashboard/news/{n.pk}/edit/").content.decode()
        self.assertIn('value="2026-12-21T10:30"', html)

    def test_rich_text_is_still_sanitised_on_server(self):
        self.login(self.admin)
        data = {
            "title": "خبر xss", "subtitle": "", "slug": "xss-news", "summary": "", "cover_alt": "",
            "body": '<p onclick="x()">سلام</p><script>alert(1)</script><a href="javascript:alert(1)">l</a>',
            "priority": "normal", "status": "draft", "visibility": "public", "meta_title": "", "meta_description": "",
            **mgmt("attachments"),
        }
        self.client.post("/dashboard/news/create/", data)
        body = News.objects.get(slug="xss-news").body
        for bad in ("script", "onclick", "javascript:"):
            self.assertNotIn(bad, body)
        self.assertIn("سلام", body)
