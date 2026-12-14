"""تست‌های اصلاحات پنل مدیر: سطل زباله، پاک‌سازی فایل‌ها، تنظیمات سایت، دفتر فعالیت، آپلود."""
import io
import os
import shutil
import tempfile
from datetime import timedelta

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import override_settings
from django.utils import timezone
from PIL import Image

from apps.core import trash
from apps.core.models import AcademicYear, Attachment, Banner, Menu, MenuItem, PublishStatus
from apps.core.testing import BaseTestCase, mgmt
from apps.dashboard.models import ActivityLog
from apps.news.models import News, NewsCategory
from apps.people.models import Person

TMP = tempfile.mkdtemp(prefix="media_v10_")


def png(name="a.png", color=(200, 30, 30)):
    buf = io.BytesIO()
    Image.new("RGB", (40, 30), color).save(buf, "PNG")
    return SimpleUploadedFile(name, buf.getvalue(), content_type="image/png")


def news_post(title, **extra):
    d = {"title": title, "subtitle": "", "slug": "", "summary": "", "body": "<p>x</p>", "cover_alt": "", "priority": "normal",
         "status": "published", "visibility": "public", "meta_title": "", "meta_description": "", **mgmt("attachments")}
    d.update(extra)
    return d


def att_fields(i, **kw):
    base = {"kind": "file", "role": "general", "title": "", "caption": "", "external_url": "", "order": str(i), "is_public": "on"}
    base.update(kw)
    return {f"attachments-{i}-{k}": v for k, v in base.items()}


@override_settings(MEDIA_ROOT=TMP)
class V10Base(BaseTestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TMP, ignore_errors=True)

    def setUp(self):
        super().setUp()
        shutil.rmtree(TMP, ignore_errors=True)
        os.makedirs(TMP, exist_ok=True)
        self.login(self.admin)

    def path(self, name):
        return os.path.join(TMP, name)

    def make_news_with_files(self, title="خبر فایل‌دار"):
        d = news_post(title, **mgmt("attachments", 1), **att_fields(0, kind="image", file=png("g.png")))
        d["cover_image"] = png("c.png")
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.post("/dashboard/news/create/", d)
        self.assertEqual(r.status_code, 302, getattr(r, "content", b"")[:300])
        return News.objects.get(title=title)


class FileCleanupTests(V10Base):
    def test_replaced_cover_old_file_is_removed(self):
        n = self.make_news_with_files()
        old = n.cover_image.name
        self.assertTrue(os.path.exists(self.path(old)))
        d = news_post(n.title, slug=n.slug)
        d["cover_image"] = png("new.png", (1, 2, 3))
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.post(f"/dashboard/news/{n.pk}/edit/", {**d, **mgmt("attachments", 1, 1),
                                 "attachments-0-id": str(n.attachments.first().pk), **att_fields(0, kind="image")})
        self.assertEqual(r.status_code, 302)
        n.refresh_from_db()
        self.assertNotEqual(n.cover_image.name, old)
        self.assertFalse(os.path.exists(self.path(old)), "عکس شاخص قدیمی باید پاک شود")
        self.assertTrue(os.path.exists(self.path(n.cover_image.name)))

    def test_unchanged_save_keeps_files(self):
        n = self.make_news_with_files()
        cover = n.cover_image.name
        a = n.attachments.first()
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(f"/dashboard/news/{n.pk}/edit/", {**news_post("عنوان تازه", slug=n.slug), **mgmt("attachments", 1, 1),
                             "attachments-0-id": str(a.pk), **att_fields(0, kind="image")})
        self.assertTrue(os.path.exists(self.path(cover)))
        self.assertTrue(os.path.exists(self.path(a.file.name)))

    def test_purge_removes_all_files_and_rows(self):
        n = self.make_news_with_files()
        cover, att = n.cover_image.name, n.attachments.first().file.name
        pk = n.pk
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.post(f"/dashboard/news/{pk}/delete/", {"mode": "purge"})
        self.assertEqual(r.status_code, 302)
        self.assertFalse(News.objects.filter(pk=pk).exists())
        self.assertFalse(Attachment.objects.filter(object_id=pk).exists())
        self.assertFalse(os.path.exists(self.path(cover)))
        self.assertFalse(os.path.exists(self.path(att)))

    def test_trash_delete_keeps_files_until_purge(self):
        n = self.make_news_with_files()
        cover = n.cover_image.name
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(f"/dashboard/news/{n.pk}/delete/", {"mode": "trash"})
        n.refresh_from_db()
        self.assertIsNotNone(n.deleted_at)
        self.assertTrue(os.path.exists(self.path(cover)), "حذف به سطل نباید فایل را پاک کند")

    def test_editor_images_removed_on_purge_unless_used_elsewhere(self):
        os.makedirs(self.path("editor/2026/01"), exist_ok=True)
        for f in ("only.png", "shared.png"):
            open(self.path(f"editor/2026/01/{f}"), "wb").write(b"x")
        a = self.news(1, body='<p><img src="/media/editor/2026/01/only.png"><img src="/media/editor/2026/01/shared.png"></p>')
        self.news(2, body='<img src="/media/editor/2026/01/shared.png">')
        with self.captureOnCommitCallbacks(execute=True):
            trash.purge_object(a)
        self.assertFalse(os.path.exists(self.path("editor/2026/01/only.png")))
        self.assertTrue(os.path.exists(self.path("editor/2026/01/shared.png")), "تصویر مشترک با خبر دیگر نباید پاک شود")

    def test_orphan_media_found_and_deleted(self):
        n = self.make_news_with_files()
        os.makedirs(self.path("junk"), exist_ok=True)
        open(self.path("junk/old.bin"), "wb").write(b"1234")
        found = [r for r, _ in trash.find_orphan_media(min_age_hours=0)]
        self.assertIn("junk/old.bin", found)
        self.assertNotIn(n.cover_image.name, found)
        self.assertEqual(trash.find_orphan_media(min_age_hours=24), [], "فایل تازه باید مهلت داشته باشد")
        count, _ = trash.delete_orphan_media(min_age_hours=0)
        self.assertEqual(count, 1)
        self.assertTrue(os.path.exists(self.path(n.cover_image.name)))


class TrashTests(V10Base):
    def test_delete_confirm_shows_both_choices_for_admin_only_purge_for_others(self):
        n = self.news(1)
        html = self.client.get(f"/dashboard/news/{n.pk}/delete/").content.decode()
        self.assertIn("انتقال به سطل زباله", html); self.assertIn("حذف دائمی", html)
        a = self.news(2, created_by=self.author1, status=PublishStatus.DRAFT, published_at=None)
        self.login(self.author1)
        html = self.client.get(f"/dashboard/news/{a.pk}/delete/").content.decode()
        self.assertIn("انتقال به سطل زباله", html); self.assertNotIn("حذف دائمی", html)
        r = self.client.post(f"/dashboard/news/{a.pk}/delete/", {"mode": "purge"})
        self.assertEqual(r.status_code, 403)
        self.assertTrue(News.objects.filter(pk=a.pk).exists())

    def test_trash_page_restore_purge_empty(self):
        a, b, c = self.news(1), self.news(2), self.news(3)
        for n in (a, b, c):
            self.client.post(f"/dashboard/news/{n.pk}/delete/", {"mode": "trash"})
        html = self.client.get("/dashboard/trash/").content.decode()
        for n in (a, b, c):
            self.assertIn(n.title, html)
        self.client.post("/dashboard/trash/", {"action": "restore", "ids": [f"news:{a.pk}"]})
        a.refresh_from_db(); self.assertIsNone(a.deleted_at)
        self.client.post("/dashboard/trash/", {"action": "purge", "ids": [f"news:{b.pk}"]})
        self.assertFalse(News.objects.filter(pk=b.pk).exists())
        self.client.post("/dashboard/trash/", {"action": "empty"})
        self.assertFalse(News.objects.filter(pk=c.pk).exists())
        self.assertTrue(News.objects.filter(pk=a.pk).exists())

    def test_trash_admin_only(self):
        for u in (self.author1, self.head):
            self.login(u)
            self.assertEqual(self.client.get("/dashboard/trash/").status_code, 403)
            self.assertEqual(self.client.post("/dashboard/trash/", {"action": "empty"}).status_code, 403)

    def test_slug_in_trash_gives_clear_message(self):
        n = self.news(1, slug="my-slug")
        self.client.post(f"/dashboard/news/{n.pk}/delete/", {"mode": "trash"})
        r = self.client.post("/dashboard/news/create/", news_post("دوم", slug="my-slug"))
        self.assertEqual(r.status_code, 400)
        self.assertContains(r, "سطل زباله", status_code=400)
        # بعد از حذف دائمی، نشانی آزاد است
        self.client.post("/dashboard/trash/", {"action": "purge", "ids": [f"news:{n.pk}"]})
        r = self.client.post("/dashboard/news/create/", news_post("دوم", slug="my-slug"))
        self.assertEqual(r.status_code, 302)

    def test_purge_trash_command(self):
        old, fresh = self.news(1), self.news(2)
        News.objects.filter(pk=old.pk).update(deleted_at=timezone.now() - timedelta(days=40))
        News.objects.filter(pk=fresh.pk).update(deleted_at=timezone.now() - timedelta(days=2))
        call_command("purge_trash", "--days", "30", verbosity=0)
        self.assertFalse(News.objects.filter(pk=old.pk).exists())
        self.assertTrue(News.objects.filter(pk=fresh.pk).exists())

    def test_nav_shows_trash_count_and_admin_link_for_admin_only(self):
        n = self.news(1)
        self.client.post(f"/dashboard/news/{n.pk}/delete/", {"mode": "trash"})
        cache.clear()
        html = self.client.get("/dashboard/").content.decode()
        self.assertIn("/dashboard/trash/", html); self.assertIn("/dashboard/data/", html)
        self.login(self.author1)
        html = self.client.get("/dashboard/").content.decode()
        self.assertNotIn("/dashboard/trash/", html); self.assertNotIn("/dashboard/data/", html)


class ContentCheckTests(V10Base):
    def post_att(self, **kw):
        return self.client.post("/dashboard/news/create/", news_post("پیوست", **mgmt("attachments", 1), **att_fields(0, **kw)))

    def test_fake_image_attachment_rejected(self):
        r = self.post_att(kind="image", file=SimpleUploadedFile("a.jpg", b"not an image", "image/jpeg"))
        self.assertEqual(r.status_code, 400)
        self.assertContains(r, "تصویر معتبری نیست", status_code=400)

    def test_real_image_accepted(self):
        self.assertEqual(self.post_att(kind="image", file=png("ok.png")).status_code, 302)

    def test_fake_pdf_and_video_rejected_real_signatures_accepted(self):
        self.assertEqual(self.post_att(kind="file", file=SimpleUploadedFile("a.pdf", b"hello world", "application/pdf")).status_code, 400)
        self.assertEqual(self.post_att(kind="video", file=SimpleUploadedFile("a.mp4", b"hello world hello", "video/mp4")).status_code, 400)
        self.assertEqual(self.post_att(kind="file", file=SimpleUploadedFile("ok.pdf", b"%PDF-1.4\n%%EOF", "application/pdf")).status_code, 302)
        self.assertEqual(self.post_att(kind="video", file=SimpleUploadedFile("ok.mp4", b"\x00\x00\x00\x18ftypmp42" + b"0" * 64, "video/mp4")).status_code, 302)
        self.assertEqual(self.post_att(kind="video", file=SimpleUploadedFile("ok.webm", b"\x1a\x45\xdf\xa3" + b"0" * 64, "video/webm")).status_code, 302)


class XhrUploadTests(V10Base):
    def test_xhr_success_returns_json_redirect_and_keeps_message(self):
        d = news_post("با نوار پیشرفت")
        d["cover_image"] = png()
        r = self.client.post("/dashboard/news/create/", d, headers={"X-Requested-With": "XMLHttpRequest"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Content-Type"].split(";")[0], "application/json")
        self.assertEqual(r.json()["redirect"], "/dashboard/news/")
        self.assertContains(self.client.get("/dashboard/news/"), "ذخیره شد")  # پیام هنوز مصرف نشده

    def test_xhr_error_returns_html_400(self):
        r = self.client.post("/dashboard/news/create/", news_post(""), headers={"X-Requested-With": "XMLHttpRequest"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("text/html", r["Content-Type"])

    def test_form_has_progress_markup(self):
        self.assertContains(self.client.get("/dashboard/news/create/"), "data-upbar")


class EditorImageTests(V10Base):
    def test_upload_ok_and_bad(self):
        r = self.client.post("/dashboard/editor/upload-image/", {"image": png("p.png")})
        self.assertEqual(r.status_code, 200)
        url = r.json()["url"]
        self.assertTrue(url.startswith("/media/editor/"))
        self.assertTrue(os.path.exists(self.path(url.removeprefix("/media/"))))
        r = self.client.post("/dashboard/editor/upload-image/", {"image": SimpleUploadedFile("x.png", b"nope", "image/png")})
        self.assertEqual(r.status_code, 400); self.assertIn("error", r.json())
        r = self.client.post("/dashboard/editor/upload-image/", {"image": SimpleUploadedFile("x.svg", b"<svg/>", "image/svg+xml")})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.client.post("/dashboard/editor/upload-image/", {}).status_code, 400)
        self.assertEqual(self.client.get("/dashboard/editor/upload-image/").status_code, 405)

    def test_anonymous_cannot_upload(self):
        self.client.logout()
        r = self.client.post("/dashboard/editor/upload-image/", {"image": png()})
        self.assertIn(r.status_code, (302, 403))

    def test_editor_has_upload_url_and_image_tag_survives(self):
        self.assertContains(self.client.get("/dashboard/news/create/"), 'data-upload-url="/dashboard/editor/upload-image/"')
        self.client.post("/dashboard/news/create/", news_post("با تصویر", slug="img-n", body='<p>a</p><img src="/media/editor/x.png" alt="t"><img src="data:image/png;base64,AA" alt="d">'))
        body = News.objects.get(slug="img-n").body
        self.assertIn('src="/media/editor/x.png"', body)
        self.assertNotIn("data:", body); self.assertNotIn('alt="d"', body)


class BaseDataTests(V10Base):
    def test_home_and_all_lists_open(self):
        self.assertEqual(self.client.get("/dashboard/data/").status_code, 200)
        from apps.dashboard.basedata import ENTITIES
        for key in ENTITIES:
            for url in (f"/dashboard/data/{key}/", f"/dashboard/data/{key}/create/", f"/dashboard/data/{key}/?q=x"):
                self.assertEqual(self.client.get(url).status_code, 200, url)
        self.assertEqual(self.client.get("/dashboard/data/nope/").status_code, 404)

    def test_admin_only(self):
        for u in (self.author1, self.head, self.viewer):
            self.login(u)
            self.assertIn(self.client.get("/dashboard/data/banners/").status_code, (302, 403))
            self.assertIn(self.client.post("/dashboard/data/banners/create/", {}).status_code, (302, 403))

    def test_banner_create_replace_delete_cleans_files(self):
        r = self.client.post("/dashboard/data/banners/create/", {
            "placement": "home_hero", "title": "بنر ۱", "subtitle": "", "alt_text": "", "link_url": "", "button_text": "",
            "order": "0", "is_active": "on", "starts_at": "", "ends_at": "", "image": png("b.png")})
        self.assertEqual(r.status_code, 302, r.content[:400])
        b = Banner.objects.get(title="بنر ۱")
        old = b.image.name
        self.assertTrue(os.path.exists(self.path(old)))
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.post(f"/dashboard/data/banners/{b.pk}/edit/", {
                "placement": "home_hero", "title": "بنر ۱", "subtitle": "", "alt_text": "", "link_url": "", "button_text": "",
                "order": "0", "is_active": "on", "starts_at": "", "ends_at": "", "image": png("b2.png", (5, 5, 5))})
        self.assertEqual(r.status_code, 302)
        b.refresh_from_db()
        self.assertFalse(os.path.exists(self.path(old)))
        new = b.image.name
        self.assertTrue(self.client.get(f"/dashboard/data/banners/{b.pk}/delete/").status_code == 200)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(f"/dashboard/data/banners/{b.pk}/delete/")
        self.assertFalse(Banner.objects.filter(pk=b.pk).exists())
        self.assertFalse(os.path.exists(self.path(new)))

    def test_person_category_tag_crud(self):
        r = self.client.post("/dashboard/data/people/create/", {"first_name": "سارا", "last_name": "احمدی", "title": "دبیر", "workplace": "",
                             "bio": "", "email": "", "phone": "", "is_active": "on"})
        self.assertEqual(r.status_code, 302, r.content[:300])
        self.assertTrue(Person.objects.filter(last_name="احمدی").exists())
        r = self.client.post("/dashboard/data/news-categories/create/", {"name": "اطلاعیه", "slug": "", "order": "0", "is_active": "on"})
        self.assertEqual(r.status_code, 302, r.content[:300])
        cat = NewsCategory.objects.get(name="اطلاعیه")
        self.assertTrue(cat.slug)
        # اسلاگ هنگام ویرایش قفل است
        self.client.post(f"/dashboard/data/news-categories/{cat.pk}/edit/", {"name": "اطلاعیه‌ها", "slug": "hacked", "order": "1", "is_active": "on"})
        cat.refresh_from_db()
        self.assertEqual(cat.name, "اطلاعیه‌ها"); self.assertNotEqual(cat.slug, "hacked")
        n = self.news(1, category=cat)
        html = self.client.get(f"/dashboard/data/news-categories/{cat.pk}/delete/").content.decode()
        self.assertIn("ارتباط", html)  # خبرها نگه داشته می‌شوند و فقط دسته خالی می‌شود
        self.client.post(f"/dashboard/data/news-categories/{cat.pk}/delete/")
        n.refresh_from_db(); self.assertIsNone(n.category)

    def test_only_one_current_academic_year(self):
        self.client.post("/dashboard/data/academic-years/create/", {"start_year": "1404", "is_current": "on"})
        self.client.post("/dashboard/data/academic-years/create/", {"start_year": "1405", "is_current": "on"})
        self.assertEqual(AcademicYear.objects.filter(is_current=True).count(), 1)
        self.assertTrue(AcademicYear.objects.get(start_year=1405).is_current)

    def test_menu_with_items(self):
        data = {"key": "footer-x", "name": "پابرگ", **mgmt("items", 2),
                "items-0-title": "درباره", "items-0-url": "/about/", "items-0-order": "0", "items-0-visibility": "public", "items-0-is_active": "on",
                "items-1-title": "تماس", "items-1-url": "/contact/", "items-1-order": "1", "items-1-visibility": "public", "items-1-is_active": "on"}
        r = self.client.post("/dashboard/data/menus/create/", data)
        self.assertEqual(r.status_code, 302, r.content[:600])
        m = Menu.objects.get(key="footer-x")
        self.assertEqual(m.items.count(), 2)
        # ویرایش: کلید قفل است
        d2 = {"key": "changed", "name": "پابرگ ۲", **mgmt("items", 2, 2)}
        for i, it in enumerate(m.items.order_by("order")):
            d2.update({f"items-{i}-id": str(it.pk), f"items-{i}-title": it.title, f"items-{i}-url": it.url, f"items-{i}-order": str(i),
                       f"items-{i}-visibility": "public", f"items-{i}-is_active": "on"})
        d2["items-1-DELETE"] = "on"
        r = self.client.post(f"/dashboard/data/menus/{m.pk}/edit/", d2)
        self.assertEqual(r.status_code, 302, r.content[:600])
        m.refresh_from_db()
        self.assertEqual(m.key, "footer-x"); self.assertEqual(m.name, "پابرگ ۲"); self.assertEqual(m.items.count(), 1)


class ActivityAndAttentionTests(V10Base):
    def test_actions_are_logged(self):
        self.client.post("/dashboard/news/create/", news_post("لاگ", slug="log-n"))
        n = News.objects.get(slug="log-n")
        self.client.post(f"/dashboard/news/{n.pk}/edit/", news_post("لاگ ۲", slug="log-n"))
        self.client.post(f"/dashboard/news/{n.pk}/archive/")
        self.client.post(f"/dashboard/news/{n.pk}/delete/", {"mode": "trash"})
        self.client.post("/dashboard/trash/", {"action": "restore", "ids": [f"news:{n.pk}"]})
        self.client.post(f"/dashboard/news/{n.pk}/delete/", {"mode": "trash"})
        self.client.post("/dashboard/trash/", {"action": "purge", "ids": [f"news:{n.pk}"]})
        acts = list(ActivityLog.objects.filter(username="admin1").values_list("action", flat=True))
        for a in ("create", "update", "status", "delete", "restore", "purge"):
            self.assertIn(a, acts)

    def test_login_and_failed_login_logged(self):
        self.client.logout()
        self.client.post("/accounts/login/", {"username": "admin1", "password": "wrong-pass"})
        self.assertTrue(ActivityLog.objects.filter(action="login_failed", object_repr="admin1").exists())
        self.client.post("/accounts/login/", {"username": "admin1", "password": "S3cure-pass-123"})
        self.assertTrue(ActivityLog.objects.filter(action="login", username="admin1").exists())

    def test_activity_page_admin_only_and_filters(self):
        self.client.post("/dashboard/news/create/", news_post("عنوان-یکتا-۷۷", slug="flt"))
        r = self.client.get("/dashboard/activity/?action=create&user=admin")
        self.assertContains(r, "عنوان-یکتا-۷۷")
        self.assertNotContains(self.client.get("/dashboard/activity/?action=purge"), "عنوان-یکتا-۷۷")
        self.assertEqual(self.client.get("/dashboard/activity/?days=abc&page=zzz").status_code, 200)
        self.login(self.author1)
        self.assertEqual(self.client.get("/dashboard/activity/").status_code, 403)

    def test_home_attention_panel(self):
        self.news(1, status=PublishStatus.REVIEW, published_at=None)
        self.news(2, status=PublishStatus.DRAFT, published_at=None)
        News.objects.filter(status=PublishStatus.DRAFT).update(updated_at=timezone.now() - timedelta(days=20))
        self.news(3)  # منتشرشده بدون تصویر شاخص
        cache.clear()
        html = self.client.get("/dashboard/").content.decode()
        self.assertIn("نیازمند توجه", html)
        self.assertIn("در انتظار تأیید", html)
        self.assertIn("پیش‌نویس‌های قدیمی", html)
        self.assertIn("بدون تصویر شاخص", html)
        self.assertIn("اسلایدر صفحهٔ اصلی بنر فعالی ندارد", html)


class MenuDropdownTests(V10Base):
    def setUp(self):
        super().setUp()
        from apps.curriculum.models import Stage
        self.menu = Menu.objects.create(key="main", name="اصلی")
        self.teachers = MenuItem.objects.create(menu=self.menu, title="آموزش معلمان", url="/teacher-resources/", order=1)
        MenuItem.objects.create(menu=self.menu, title="خانه", url="/", order=0)
        self.s1 = Stage.objects.create(name="ابتدایی", order=1)
        self.s2 = Stage.objects.create(name="متوسطه اول", order=2)
        Stage.objects.create(name="غیرفعال", order=3, is_active=False)
        cache.clear()

    def test_stage_submenu_builder_creates_children_once(self):
        url = f"/dashboard/data/menus/{self.menu.pk}/stage-submenu/"
        self.client.post(url, {"parent": self.teachers.pk})
        kids = list(self.teachers.children.order_by("order"))
        titles = [k.title for k in kids]
        self.assertEqual(titles, ["متوسطه دوم", "ابتدایی", "متوسطه اول"])  # به ترتیب مقطع؛ غیرفعال نیست
        self.assertEqual(kids[1].url, f"/teacher-resources/?stage={self.s1.slug}")
        self.client.post(url, {"parent": self.teachers.pk})  # دوباره: تکراری نمی‌سازد
        self.assertEqual(self.teachers.children.count(), 3)
        self.assertEqual(self.client.post(url, {"parent": 999999}).status_code, 302)
        self.assertEqual(self.client.get(url).status_code, 405)

    def test_stage_submenu_admin_only(self):
        self.login(self.author1)
        r = self.client.post(f"/dashboard/data/menus/{self.menu.pk}/stage-submenu/", {"parent": self.teachers.pk})
        self.assertIn(r.status_code, (302, 403))
        self.assertEqual(self.teachers.children.count(), 0)

    def test_public_menu_renders_dropdown_and_active_child(self):
        self.client.post(f"/dashboard/data/menus/{self.menu.pk}/stage-submenu/", {"parent": self.teachers.pk})
        cache.clear()
        self.client.logout()
        html = self.client.get("/").content.decode()
        self.assertIn('class="has-sub"', html); self.assertIn('class="sub-toggle"', html)
        self.assertIn(f"/teacher-resources/?stage={self.s1.slug}", html)
        self.assertEqual(html.count('class="has-sub"'), 1)  # «خانه» زیرمنو ندارد
        self.assertIn('class="to-top"', html)
        html = self.client.get(f"/teacher-resources/?stage={self.s2.slug}").content.decode()
        self.assertRegex(html, r'<a href="/teacher-resources/\?stage=%s" aria-current="page">' % self.s2.slug)
        self.assertNotRegex(html, r'<a href="/teacher-resources/\?stage=%s" aria-current="page">' % self.s1.slug)
        self.assertRegex(html, r'<a href="/teacher-resources/" aria-current="page">')  # والد هم فعال است

    def test_private_child_hidden_from_anonymous(self):
        MenuItem.objects.create(menu=self.menu, parent=self.teachers, title="مخفی", url="/x/", visibility="members")
        cache.clear()
        self.client.logout()
        self.assertNotIn("مخفی", self.client.get("/").content.decode())
