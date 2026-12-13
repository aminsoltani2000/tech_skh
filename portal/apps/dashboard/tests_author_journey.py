"""مسیر کامل «مدیر دسترسی می‌دهد ← همکار محتوا می‌فرستد ← مدیر تأیید می‌کند ← در سایت دیده می‌شود».

همه‌چیز از راه صفحه‌های واقعی داشبورد (نه ساخت مستقیم در دیتابیس) انجام می‌شود تا کل زنجیره آزمایش شود.
"""
import io
import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, override_settings
from django.urls import reverse
from PIL import Image

from apps.accounts.models import Role, User
from apps.core.models import PublishStatus
from apps.core.testing import BaseTestCase, mgmt
from apps.news.models import News
from apps.reports.models import Report

from .tests import news_post

TMP = tempfile.mkdtemp(prefix="author_journey_")
STRONG = "Zx9-strong-pass-77"


def user_post(**kw):
    data = {"first_name": "علی", "last_name": "رضایی", "username": "newwriter", "phone": "", "email": "",
            "title": "نویسنده", "role": "staff", "module_perms": ["news"], "is_active": "on",
            "password1": STRONG, "password2": STRONG}
    data.update(kw)
    return {k: v for k, v in data.items() if v is not None}


def png(name="cover.png"):
    buf = io.BytesIO()
    Image.new("RGB", (64, 40), (30, 120, 160)).save(buf, "PNG")
    return SimpleUploadedFile(name, buf.getvalue(), content_type="image/png")


@override_settings(MEDIA_ROOT=TMP)
class AuthorJourneyTests(BaseTestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TMP, ignore_errors=True)

    def grant(self, **kw):
        """مدیر از صفحهٔ «کاربران» یک همکار می‌سازد؛ برمی‌گرداند همان کاربر را."""
        self.login(self.admin)
        r = self.client.post(reverse("dashboard:users_create"), user_post(**kw))
        self.assertEqual(r.status_code, 302, getattr(r, "context", None) and r.context["form"].errors)
        self.client.logout()
        return User.objects.get(username=kw.get("username", "newwriter"))

    def writer_client(self, username="newwriter"):
        c = Client()
        self.assertTrue(c.login(username=username, password=STRONG), "ورود با گذرواژهٔ تعیین‌شده توسط مدیر ممکن نیست")
        return c

    # ───────────────────────── قبل از دسترسی ─────────────────────────
    def test_user_without_grant_cannot_enter_dashboard(self):
        User.objects.create_user("plain", password=STRONG)  # بیننده / بدون دسترسی
        c = Client()
        c.login(username="plain", password=STRONG)
        self.assertEqual(c.get("/dashboard/news/create/").status_code, 403)

    # ───────────────────────── مسیر اصلی (بدون انتشار مستقیم) ─────────────────────────
    def test_full_journey_news_with_cover_upload_review_publish_public(self):
        u = self.grant()
        self.assertEqual((u.role, u.module_perms, u.can_publish), (Role.STAFF, ["news"], False))

        c = self.writer_client()
        self.assertEqual(c.get("/dashboard/").status_code, 200)
        self.assertEqual(c.get(reverse("dashboard:news_create")).status_code, 200)

        # همکار می‌خواهد مستقیم «منتشر» کند؛ باید جلویش گرفته شود (فقط پیش‌نویس/ارسال برای تأیید)
        r = c.post(reverse("dashboard:news_create"),
                   news_post("خبر همکار", status="published", cover_image=png(), cover_alt="تصویر آزمایشی"))
        news = News.objects.filter(title="خبر همکار").first()
        if news is None:  # فرم می‌تواند وضعیت نامجاز را رد کند؛ هر دو رفتار امن است
            self.assertEqual(r.status_code, 400)
            r = c.post(reverse("dashboard:news_create"),
                       news_post("خبر همکار", status="draft", cover_image=png(), cover_alt="تصویر آزمایشی"))
            self.assertEqual(r.status_code, 302)
            news = News.objects.get(title="خبر همکار")
        self.assertNotEqual(news.status, PublishStatus.PUBLISHED, "همکار بدون «انتشار مستقیم» نباید بتواند منتشر کند")
        self.assertEqual(news.created_by, u)
        self.assertTrue(news.cover_image, "تصویر شاخص ذخیره نشد")

        # در سایت دیده نمی‌شود
        self.assertEqual(Client().get(news.get_absolute_url()).status_code, 404)
        self.assertNotContains(Client().get("/news/"), "خبر همکار")

        # ارسال برای تأیید (اگر هنوز پیش‌نویس است)
        if news.status == PublishStatus.DRAFT:
            r = c.post(reverse("dashboard:news_bulk"), {"action": "review", "ids": [news.pk]})
            self.assertEqual(r.status_code, 302)
            news.refresh_from_db()
        self.assertEqual(news.status, PublishStatus.REVIEW)

        # همکار نمی‌تواند خودش منتشر کند (نه از لیست، نه از دکمهٔ وضعیت)
        self.assertEqual(c.post(reverse("dashboard:news_action", args=[news.pk, "publish"])).status_code, 403)
        self.assertEqual(c.post(reverse("dashboard:news_bulk"), {"action": "publish", "ids": [news.pk]}).status_code, 403)
        news.refresh_from_db()
        self.assertEqual(news.status, PublishStatus.REVIEW)

        # مدیر خبر را در صف خودش می‌بیند و منتشر می‌کند
        a = Client()
        a.force_login(self.admin)
        self.assertContains(a.get(reverse("dashboard:news_list")), "خبر همکار")
        with self.captureOnCommitCallbacks(execute=True):  # ابطال کش عمومی بعد از commit اجرا می‌شود (در TestCase باید دستی اجرا شود)
            self.assertEqual(a.post(reverse("dashboard:news_action", args=[news.pk, "publish"])).status_code, 302)
        news.refresh_from_db()
        self.assertEqual(news.status, PublishStatus.PUBLISHED)
        self.assertIsNotNone(news.published_at)

        # حالا برای همه در سایت هست
        anon = Client()
        self.assertEqual(anon.get(news.get_absolute_url()).status_code, 200)
        self.assertContains(anon.get("/news/"), "خبر همکار")

        # پس از انتشار، همکار دیگر نمی‌تواند آن را ویرایش یا حذف کند
        self.assertEqual(c.post(reverse("dashboard:news_edit", args=[news.pk]), news_post("دستکاری")).status_code, 403)
        c.post(reverse("dashboard:news_delete", args=[news.pk]))
        news.refresh_from_db()
        self.assertFalse(getattr(news, "is_deleted", False))
        self.assertEqual(news.title, "خبر همکار")

    # ───────────────────────── محدودیت‌ها ─────────────────────────
    def test_writer_only_reaches_ticked_sections(self):
        self.grant(module_perms=["news"])
        c = self.writer_client()
        self.assertEqual(c.get(reverse("dashboard:news_create")).status_code, 200)
        for url in ("/dashboard/webinars/create/", "/dashboard/reports/create/", "/dashboard/users/",
                    "/dashboard/data/", "/dashboard/system/", "/dashboard/pages/create/"):
            self.assertIn(c.get(url).status_code, (403, 404), url)

    def test_writer_cannot_touch_other_peoples_content(self):
        self.grant()
        other = self.news(1, title="خبر دیگران", created_by=self.author1, status=PublishStatus.DRAFT)
        c = self.writer_client()
        self.assertEqual(c.get(reverse("dashboard:news_edit", args=[other.pk])).status_code, 404)
        self.assertEqual(c.post(reverse("dashboard:news_edit", args=[other.pk]), news_post("هک")).status_code, 404)
        self.assertNotContains(c.get(reverse("dashboard:news_list")), "خبر دیگران")

    def test_ticks_can_be_extended_later_to_articles_reports(self):
        u = self.grant(module_perms=["news"])
        c = self.writer_client()
        self.assertIn(c.get("/dashboard/reports/create/").status_code, (403, 404))
        # مدیر بخش «گزارش‌ها» را هم تیک می‌زند
        a = Client()
        a.force_login(self.admin)
        r = a.post(reverse("dashboard:users_edit", args=[u.pk]),
                   user_post(module_perms=["news", "reports"], password1="", password2=""))
        self.assertEqual(r.status_code, 302)
        self.assertEqual(c.get("/dashboard/reports/create/").status_code, 200)
        data = {"title": "گزارش همکار", "summary": "", "body": "<p>متن</p>", "category": "", "report_date": "",
                "slug": "", "status": "draft", "visibility": "public", "meta_title": "", "meta_description": "",
                **mgmt("attachments")}
        r = c.post(reverse("dashboard:reports_create"), data)
        self.assertIn(r.status_code, (302, 400), "پاسخ غیرمنتظره")
        if r.status_code == 302:
            self.assertEqual(Report.objects.get(title="گزارش همکار").created_by, u)

    def test_revoking_access_takes_effect_immediately(self):
        u = self.grant()
        c = self.writer_client()
        self.assertEqual(c.get(reverse("dashboard:news_create")).status_code, 200)
        a = Client()
        a.force_login(self.admin)
        a.post(reverse("dashboard:users_edit", args=[u.pk]),
               user_post(module_perms=["webinars"], password1="", password2=""))
        self.assertIn(c.get(reverse("dashboard:news_create")).status_code, (403, 404))
        u.refresh_from_db()
        a.post(reverse("dashboard:users_edit", args=[u.pk]),
               user_post(module_perms=["news"], is_active=None, password1="", password2=""))  # غیرفعال‌کردن حساب
        self.assertEqual(c.get(reverse("dashboard:news_create")).status_code, 302)  # دیگر وارد نیست

    # ───────────────────────── انتشار مستقیم ─────────────────────────
    def test_direct_publish_right_lets_writer_publish_without_admin(self):
        self.grant(can_publish="on")
        c = self.writer_client()
        r = c.post(reverse("dashboard:news_create"), news_post("خبر مستقیم", status="published"))
        self.assertEqual(r.status_code, 302)
        news = News.objects.get(title="خبر مستقیم")
        self.assertEqual(news.status, PublishStatus.PUBLISHED)
        self.assertEqual(Client().get(news.get_absolute_url()).status_code, 200)
