"""آزمون‌های نسخهٔ ۱۱ پنل: لاگ دقیق، پیش‌نمایش، کاربران (دعوت/بازنشانی/حذف/گروهی)، فرم‌های ساده‌تر و خروجی CSV."""
import re

from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.accounts.models import Role, User
from apps.contact.models import ContactMessage
from apps.core.models import PublishStatus
from apps.core.testing import PW, BaseTestCase, mgmt
from apps.curriculum.models import Stage
from apps.news.models import News

from .models import ActivityLog
from .tests import news_post


def acts(**kw):
    return ActivityLog.objects.filter(**kw)


class ActivityDetailTests(BaseTestCase):
    def test_update_logs_changed_fields(self):
        n = self.news(1, status=PublishStatus.DRAFT, published_at=None, created_by=self.admin)
        self.login(self.admin)
        r = self.client.post(reverse("dashboard:news_edit", args=[n.pk]),
                             news_post(title="عنوان تازه", slug=n.slug, status="published"))
        self.assertEqual(r.status_code, 302)
        row = acts(action="update", module="اخبار").latest("id")
        self.assertIn("عنوان", row.detail)
        self.assertIn("وضعیت (پیش‌نویس ← منتشرشده)", row.detail)

    def test_create_message_and_log(self):
        self.login(self.admin)
        r = self.client.post(reverse("dashboard:news_create"), news_post(title="خبر نو"), follow=True)
        self.assertContains(r, "ایجاد و ذخیره شد")
        self.assertTrue(acts(action="create", module="اخبار", object_repr="خبر نو").exists())

    def test_password_never_in_log_detail(self):
        u = User.objects.create_user("target1", password=PW)
        self.login(self.admin)
        self.client.post(reverse("dashboard:users_edit", args=[u.pk]), {
            "username": "target1", "first_name": "علی", "last_name": "رضایی", "email": "", "phone": "", "role": "viewer",
            "is_active": "on", "password1": "Brand-new-pass-777", "password2": "Brand-new-pass-777"})
        row = acts(action="update", module="کاربران").latest("id")
        self.assertIn("گذرواژه", row.detail)
        self.assertNotIn("Brand-new", row.detail)

    def test_logout_and_password_change_logged(self):
        self.login(self.admin)
        self.client.post(reverse("dashboard:password"), {
            "old_password": PW, "new_password1": "Another-long-pass-55", "new_password2": "Another-long-pass-55"})
        self.assertTrue(acts(action="password", username="admin1").exists())
        self.client.post(reverse("accounts:logout"))
        self.assertTrue(acts(action="logout", username="admin1").exists())

    def test_curriculum_changes_logged(self):
        self.login(self.admin)
        self.client.post(reverse("dashboard:curriculum_create", args=["stages"]), {"name": "مقطع نو", "slug": "new-stage", "order": 1, "is_active": "on"})
        st = Stage.objects.get(slug="new-stage")
        self.assertTrue(acts(action="create", object_repr="مقطع نو").exists())
        self.client.post(reverse("dashboard:curriculum_delete", args=["stages", st.pk]))
        self.assertTrue(acts(action="purge", object_repr="مقطع نو").exists())

    def test_contact_status_change_logged(self):
        m = ContactMessage.objects.create(full_name="رضا", subject="سلام", message="متن")
        self.login(self.admin)
        r = self.client.post(reverse("dashboard:contact_detail", args=[m.pk]), {"status": "replied", "internal_note": "ok"})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(acts(action="status", module="پیام‌های تماس").exists())

    def test_object_history_filter_and_csv(self):
        n = self.news(1, created_by=self.admin)
        self.login(self.admin)
        self.client.post(reverse("dashboard:news_edit", args=[n.pk]), news_post(title="ویرایش", slug=n.slug, status="published"))
        r = self.client.get(reverse("dashboard:activity") + f"?module=اخبار&object_id={n.pk}")
        self.assertContains(r, "ویرایش")
        csv_r = self.client.get(reverse("dashboard:activity") + "?export=csv")
        self.assertEqual(csv_r.status_code, 200)
        self.assertIn("text/csv", csv_r["Content-Type"])
        body = csv_r.content.decode("utf-8")
        self.assertTrue(body.startswith("\ufeff"))
        self.assertIn("زمان", body.splitlines()[0])

    def test_csv_blocks_formula_injection_and_is_admin_only(self):
        from .activity import log

        log(self.admin, "create", label="=HYPERLINK(\"http://x\")", module="اخبار")
        self.login(self.admin)
        body = self.client.get(reverse("dashboard:activity") + "?export=csv").content.decode("utf-8")
        self.assertIn("'=HYPERLINK", body)
        self.login(self.author1)
        self.assertEqual(self.client.get(reverse("dashboard:activity") + "?export=csv").status_code, 403)


class PreviewTests(BaseTestCase):
    def setUp(self):
        super().setUp()
        self.draft = self.news(1, status=PublishStatus.DRAFT, published_at=None, created_by=self.author1, title="پیش‌نویس محرمانه")

    def test_public_cannot_see_draft_but_admin_preview_works(self):
        self.assertEqual(self.client.get(self.draft.get_absolute_url()).status_code, 404)
        self.login(self.admin)
        r = self.client.get(reverse("dashboard:news_preview", args=[self.draft.pk]))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "preview-bar")
        self.assertContains(r, "پیش‌نویس محرمانه")
        self.assertIn("no-store", r["Cache-Control"])
        self.assertIn("noindex", r["X-Robots-Tag"])

    def test_preview_does_not_count_view(self):
        self.login(self.admin)
        self.client.get(reverse("dashboard:news_preview", args=[self.draft.pk]))
        self.draft.refresh_from_db()
        self.assertEqual(self.draft.view_count, 0)

    def test_author_previews_own_but_not_others(self):
        self.login(self.author1)
        self.assertEqual(self.client.get(reverse("dashboard:news_preview", args=[self.draft.pk])).status_code, 200)
        self.login(self.author2)
        self.assertEqual(self.client.get(reverse("dashboard:news_preview", args=[self.draft.pk])).status_code, 404)

    def test_viewer_and_anonymous_blocked(self):
        url = reverse("dashboard:news_preview", args=[self.draft.pk])
        self.assertEqual(self.client.get(url).status_code, 302)
        self.login(self.viewer)
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_list_and_form_show_preview_links(self):
        self.login(self.admin)
        self.assertContains(self.client.get(reverse("dashboard:news_list")), f"/dashboard/news/{self.draft.pk}/preview/")
        self.assertContains(self.client.get(reverse("dashboard:news_edit", args=[self.draft.pk])), "پیش‌نمایش")


class BulkTests(BaseTestCase):
    def test_author_bulk_review_only_own_drafts(self):
        a = self.news(1, status=PublishStatus.DRAFT, published_at=None, created_by=self.author1)
        b = self.news(2, status=PublishStatus.PUBLISHED, created_by=self.author1)
        self.login(self.author1)
        self.client.post(reverse("dashboard:news_bulk"), {"action": "review", "ids": [a.pk, b.pk]})
        a.refresh_from_db(); b.refresh_from_db()
        self.assertEqual(a.status, PublishStatus.REVIEW)
        self.assertEqual(b.status, PublishStatus.PUBLISHED)

    def test_author_cannot_bulk_publish(self):
        a = self.news(1, status=PublishStatus.DRAFT, published_at=None, created_by=self.author1)
        self.login(self.author1)
        self.assertEqual(self.client.post(reverse("dashboard:news_bulk"), {"action": "publish", "ids": [a.pk]}).status_code, 403)

    def test_admin_bulk_publish_reports_count_and_skips_same_state(self):
        a = self.news(1, status=PublishStatus.DRAFT, published_at=None)
        b = self.news(2, status=PublishStatus.PUBLISHED)
        self.login(self.admin)
        r = self.client.post(reverse("dashboard:news_bulk"), {"action": "publish", "ids": [a.pk, b.pk]}, follow=True)
        self.assertContains(r, "1 مورد منتشر شد")
        self.assertContains(r, "از قبل در همین وضعیت")

    def test_empty_selection_gives_persian_hint(self):
        self.login(self.admin)
        r = self.client.post(reverse("dashboard:news_bulk"), {"action": "publish"}, follow=True)
        self.assertContains(r, "هیچ موردی انتخاب نشده")

    def test_creator_filter_for_admin(self):
        self.news(1, created_by=self.author1, title="خبر الف")
        self.news(2, created_by=self.author2, title="خبر ب")
        self.login(self.admin)
        r = self.client.get(reverse("dashboard:news_list") + f"?creator={self.author1.pk}")
        self.assertContains(r, "خبر الف")
        self.assertNotContains(r, "خبر ب")


class FormUxTests(BaseTestCase):
    def test_more_settings_collapsed_by_default_and_attachment_extras_folded(self):
        self.login(self.admin)
        html = self.client.get(reverse("dashboard:news_create")).content.decode()
        m = re.search(r'<details class="more" data-more([^>]*)>', html)
        self.assertIsNotNone(m)
        self.assertNotIn("open", m.group(1))
        self.assertIn("تنظیمات بیشتر", html)
        self.assertIn('class="fs-more"', html)
        self.assertIn("گزینه‌های بیشتر", html)

    def test_news_form_main_fields_and_more_settings(self):
        self.login(self.admin)
        ctx = self.client.get(reverse("dashboard:news_create")).context
        self.assertEqual([f.name for f in ctx["main_fields"]], ["title", "cover_image", "body", "summary"])
        more = {f.name for g in ctx["more_groups"] for f in g["fields"]}
        for n in ("status", "visibility", "priority", "slug", "tags", "meta_title", "cover_alt", "subtitle"):
            self.assertIn(n, more)

    def test_webinar_and_content_main_fields(self):
        self.login(self.admin)
        w = [f.name for f in self.client.get(reverse("dashboard:webinars_create")).context["main_fields"]]
        self.assertEqual(w[:6], ["title", "cover_image", "summary", "body", "starts_at", "ends_at"])
        c = [f.name for f in self.client.get(reverse("dashboard:educational_content_create")).context["main_fields"]]
        for n in ("title", "cover_image", "resource_kind", "course", "chapter_new", "topic_new"):
            self.assertIn(n, c)

    def test_sidebar_has_collapsible_groups(self):
        self.login(self.admin)
        html = self.client.get(reverse("dashboard:home")).content.decode()
        for g in ("reports", "content", "manage"):
            self.assertIn(f'data-group="{g}"', html)

    def test_help_texts_present(self):
        self.login(self.admin)
        self.assertContains(self.client.get(reverse("dashboard:news_create")), "عنوانی کوتاه و گویا")

    def test_error_summary_lists_persian_labels_and_anchors(self):
        self.login(self.admin)
        r = self.client.post(reverse("dashboard:news_create"), news_post(title=""))
        self.assertEqual(r.status_code, 400)
        self.assertContains(r, "data-error-summary", status_code=400)
        self.assertContains(r, 'href="#id_title"', status_code=400)
        self.assertContains(r, "عنوان", status_code=400)

    def test_more_settings_opens_when_it_has_errors(self):
        self.login(self.admin)
        r = self.client.post(reverse("dashboard:news_create"), news_post(slug="bad slug with spaces!!"))
        self.assertEqual(r.status_code, 400)
        html = r.content.decode()
        m = re.search(r'<details class="more" data-more([^>]*)>', html)
        self.assertIn("open", m.group(1))

    def test_attachment_row_error_still_visible(self):
        self.login(self.admin)
        data = news_post(**{**mgmt("attachments", total=1), "attachments-0-kind": "image", "attachments-0-role": "general",
                            "attachments-0-order": "0", "attachments-0-is_public": "on"})
        data["attachments-0-file"] = SimpleUploadedFile("fake.png", b"not-an-image", content_type="image/png")
        r = self.client.post(reverse("dashboard:news_create"), data)
        self.assertEqual(r.status_code, 400)
        self.assertContains(r, 'id="fs-attachments"', status_code=400)
        self.assertContains(r, "err", status_code=400)


class UserManagementTests(BaseTestCase):
    def user_post(self, **kw):
        base = {"username": "newbie", "first_name": "نو", "last_name": "کاربر", "email": "", "phone": "", "role": "staff", "module_perms": ["news"], "is_active": "on"}
        base.update(kw)
        return base

    def test_create_requires_password_or_invite(self):
        self.login(self.admin)
        r = self.client.post(reverse("dashboard:users_create"), self.user_post())
        self.assertEqual(r.status_code, 400)
        self.assertContains(r, "گذرواژه بنویسید", status_code=400)
        r = self.client.post(reverse("dashboard:users_create"), self.user_post(password1="x" * 12, password2="x" * 12, invite="on"))
        self.assertEqual(r.status_code, 400)
        self.assertFalse(User.objects.filter(username="newbie").exists())

    def test_invite_flow_end_to_end(self):
        self.login(self.admin)
        r = self.client.post(reverse("dashboard:users_create"), self.user_post(invite="on"), follow=True)
        self.assertEqual(r.status_code, 200)
        link = re.search(r'value="(http[^"]+/accounts/reset/[^"]+)"', r.content.decode()).group(1)
        u = User.objects.get(username="newbie")
        self.assertFalse(u.has_usable_password())
        self.assertIn("no-store", r["Cache-Control"])
        self.assertTrue(acts(action="password", object_repr=str(u)).exists())
        self.assertNotIn(link.split("/accounts/reset/")[1], "".join(ActivityLog.objects.values_list("detail", flat=True)))

        invitee = self.client_class()
        path = "/accounts/reset/" + link.split("/accounts/reset/")[1]
        r1 = invitee.get(path, follow=True)
        self.assertContains(r1, "تعیین گذرواژهٔ جدید")
        post_url = r1.redirect_chain[-1][0]
        r2 = invitee.post(post_url, {"new_password1": "Chosen-by-user-91", "new_password2": "Chosen-by-user-91"}, follow=True)
        self.assertContains(r2, "گذرواژه ثبت شد")
        self.assertTrue(invitee.login(username="newbie", password="Chosen-by-user-91"))
        # لینک یک‌بارمصرف است
        again = self.client_class().get(path, follow=True)
        self.assertContains(again, "این لینک معتبر نیست")

    def test_link_page_get_is_confirm_only_and_post_logs(self):
        u = User.objects.create_user("forgot1", password=PW, role=Role.STAFF)
        self.login(self.admin)
        r = self.client.get(reverse("dashboard:users_link", args=[u.pk]))
        self.assertNotContains(r, "/accounts/reset/")
        self.assertFalse(acts(action="password").exists())
        r = self.client.post(reverse("dashboard:users_link", args=[u.pk]))
        self.assertContains(r, "/accounts/reset/")
        self.assertTrue(acts(action="password", detail__contains="بازنشانی").exists())

    def test_link_for_inactive_user_refused(self):
        u = User.objects.create_user("off1", password=PW, is_active=False)
        self.login(self.admin)
        r = self.client.post(reverse("dashboard:users_link", args=[u.pk]), follow=True)
        self.assertContains(r, "غیرفعال است")

    def test_link_views_admin_only(self):
        u = User.objects.create_user("t2", password=PW)
        self.login(self.author1)
        for name in ("users_link", "users_delete"):
            self.assertEqual(self.client.get(reverse(f"dashboard:{name}", args=[u.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse("dashboard:users_bulk"), {"action": "deactivate", "ids": [u.pk]}).status_code, 403)

    def test_delete_user_keeps_content(self):
        u = User.objects.create_user("gone1", password=PW, role=Role.STAFF)
        n = self.news(1, created_by=u)
        self.login(self.admin)
        self.assertContains(self.client.get(reverse("dashboard:users_delete", args=[u.pk])), "حذف کاربر")
        r = self.client.post(reverse("dashboard:users_delete", args=[u.pk]), follow=True)
        self.assertContains(r, "برای همیشه حذف شد")
        self.assertFalse(User.objects.filter(pk=u.pk).exists())
        n.refresh_from_db()
        self.assertIsNone(n.created_by)
        self.assertTrue(acts(action="purge", module="کاربران").exists())

    def test_cannot_delete_self_or_last_admin(self):
        self.login(self.admin)
        r = self.client.post(reverse("dashboard:users_delete", args=[self.admin.pk]), follow=True)
        self.assertContains(r, "نمی‌توانید حذف کنید")
        self.assertTrue(User.objects.filter(pk=self.admin.pk).exists())
        admin2 = User.objects.create_user("admin2", password=PW, role=Role.ADMIN)
        self.login(admin2)
        self.client.post(reverse("dashboard:users_delete", args=[self.admin.pk]))
        self.assertFalse(User.objects.filter(pk=self.admin.pk).exists())  # دو مدیر بود؛ حذف یکی مجاز
        r = self.client.post(reverse("dashboard:users_delete", args=[admin2.pk]), follow=True)  # خودش و آخرین مدیر
        self.assertTrue(User.objects.filter(pk=admin2.pk).exists())

    def test_form_guards_last_active_admin(self):
        """دفاع در عمق: حتی بدون مدیر دیگرِ فعالِ عامل، تنها مدیر فعال تنزل/غیرفعال نمی‌شود."""
        from .forms import UserForm

        data = self.user_post(username="admin1", role="staff")
        form = UserForm(data, instance=self.admin, acting_user=None)
        self.assertFalse(form.is_valid())
        self.assertIn("آخرین مدیر فعال", " ".join(form.errors["role"]))
        data = self.user_post(username="admin1", role="admin")
        data.pop("is_active")
        form = UserForm(data, instance=self.admin, acting_user=None)
        self.assertFalse(form.is_valid())
        self.assertIn("آخرین مدیر فعال", " ".join(form.errors["is_active"]))
        User.objects.create_user("admin2", password=PW, role=Role.ADMIN)
        form = UserForm(self.user_post(username="admin1", role="staff"), instance=self.admin, acting_user=None)
        self.assertTrue(form.is_valid())  # مدیر فعال دیگری هست

    def test_bulk_deactivate_skips_self_and_last_admin(self):
        u1 = User.objects.create_user("b1", password=PW, role=Role.STAFF)
        u2 = User.objects.create_user("b2", password=PW, role=Role.STAFF)
        self.login(self.admin)
        r = self.client.post(reverse("dashboard:users_bulk"), {"action": "deactivate", "ids": [u1.pk, u2.pk, self.admin.pk]}, follow=True)
        self.assertContains(r, "2 حساب غیرفعال شد")
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)
        self.assertFalse(User.objects.get(pk=u1.pk).is_active)
        r = self.client.post(reverse("dashboard:users_bulk"), {"action": "activate", "ids": [u1.pk]}, follow=True)
        self.assertContains(r, "1 حساب فعال شد")
        self.assertEqual(self.client.post(reverse("dashboard:users_bulk"), {"action": "nuke", "ids": [u1.pk]}).status_code, 404)

    def test_user_list_filters_and_counts(self):
        User.objects.create_user("off2", password=PW, is_active=False, role=Role.STAFF)
        self.login(self.admin)
        r = self.client.get(reverse("dashboard:users_list") + "?state=inactive")
        self.assertContains(r, "off2")
        self.assertNotContains(r, "author1")
        self.assertContains(self.client.get(reverse("dashboard:users_list")), "کاربر")

    def test_users_pages_render(self):
        u = User.objects.create_user("render1", password=PW)
        self.login(self.admin)
        for url in (reverse("dashboard:users_list"), reverse("dashboard:users_create"), reverse("dashboard:users_edit", args=[u.pk]),
                    reverse("dashboard:users_delete", args=[u.pk]), reverse("dashboard:users_link", args=[u.pk])):
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_reset_link_rate_limited_garbage_token(self):
        r = self.client.get("/accounts/reset/Zm9v/not-a-token/", follow=True)
        self.assertContains(r, "این لینک معتبر نیست")
