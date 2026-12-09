"""بازبینی مستقل نقش‌ها: مالکیت محتوا، جعل فرم، کلیک چندباره، ورود پیامکی، XSS، CSRF."""
from unittest import mock

from django.core.cache import cache
from django.test import Client
from django.urls import reverse

from apps.accounts.models import Role, User
from apps.core.models import PublishStatus
from apps.core.testing import PW, BaseTestCase, mgmt, past
from apps.news.models import News
from apps.sms.models import LoginCode, SmsSettings
from apps.webinars.models import Webinar

from .tests import news_post
from .tests_roles import user_data


def staff(name, perms=("news",), **kw):
    return User.objects.create_user(name, password=PW, role=Role.STAFF, module_perms=list(perms),
                                    first_name="ن", last_name="ف", **kw)


class AdminManagementTests(BaseTestCase):
    def test_admin_can_create_new_admin_who_can_do_everything(self):
        self.login(self.admin)
        r = self.client.post(reverse("dashboard:users_create"), user_data(username="boss2", role="admin", module_perms=[]))
        self.assertEqual(r.status_code, 302, getattr(r, "content", b"")[:300])
        boss = User.objects.get(username="boss2")
        self.assertEqual(boss.role, Role.ADMIN)
        self.assertTrue(boss.is_superuser and boss.is_staff)
        # ورود واقعی از صفحهٔ ورود
        c = Client()
        r = c.post(reverse("accounts:login"), {"username": "boss2", "password": "Zx9-strong-pass-77"})
        self.assertRedirects(r, reverse("dashboard:home"), fetch_redirect_response=False)
        for url in ("/dashboard/users/", "/dashboard/pages/", "/dashboard/sms/", "/dashboard/analytics/", "/dashboard/trash/"):
            self.assertEqual(c.get(url).status_code, 200, url)

    def test_staff_cannot_touch_users_endpoints(self):
        t = staff("t1")
        self.login(t)
        evil = user_data(username="t1", role="admin", module_perms=[], password1="", password2="")
        self.assertEqual(self.client.post(reverse("dashboard:users_edit", args=[t.pk]), evil).status_code, 403)
        self.assertEqual(self.client.post(reverse("dashboard:users_create"), user_data(username="x", role="admin")).status_code, 403)
        self.assertEqual(self.client.post(reverse("dashboard:users_delete", args=[self.admin.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse("dashboard:users_link", args=[self.admin.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse("dashboard:users_bulk"), {"action": "deactivate", "ids": [self.admin.pk]}).status_code, 403)
        t.refresh_from_db(); self.admin.refresh_from_db()
        self.assertEqual(t.role, Role.STAFF)
        self.assertTrue(self.admin.is_active)

    def test_last_admin_cannot_be_demoted_deactivated_or_deleted(self):
        self.login(self.admin)
        base = dict(username="admin1", first_name="م", last_name="د", role="staff", module_perms=["news"], is_active="on")
        self.assertEqual(self.client.post(reverse("dashboard:users_edit", args=[self.admin.pk]), base).status_code, 400)
        self.assertEqual(self.client.post(reverse("dashboard:users_delete", args=[self.admin.pk])).status_code, 302)
        self.admin.refresh_from_db()
        self.assertEqual(self.admin.role, Role.ADMIN)
        self.assertTrue(User.objects.filter(pk=self.admin.pk).exists())

    def test_demoted_admin_loses_access_on_next_request(self):
        second = User.objects.create_user("boss3", password=PW, role=Role.ADMIN, first_name="ب", last_name="ب")
        c = Client(); c.force_login(second)
        self.assertEqual(c.get("/dashboard/users/").status_code, 200)
        self.login(self.admin)
        r = self.client.post(reverse("dashboard:users_edit", args=[second.pk]),
                             dict(username="boss3", first_name="ب", last_name="ب", role="staff", module_perms=["news"], is_active="on"))
        self.assertEqual(r.status_code, 302)
        self.assertEqual(c.get("/dashboard/users/").status_code, 403)
        self.assertEqual(c.get("/dashboard/sms/").status_code, 403)

    def test_password_change_by_admin_logs_target_out(self):
        t = staff("t2")
        c = Client(); c.force_login(t)
        self.assertEqual(c.get("/dashboard/news/").status_code, 200)
        self.login(self.admin)
        self.client.post(reverse("dashboard:users_edit", args=[t.pk]),
                         user_data(username="t2", module_perms=["news"], password1="Another-pass-4455", password2="Another-pass-4455"))
        self.assertNotEqual(c.get("/dashboard/news/").status_code, 200)

    def test_phone_with_persian_digits_is_accepted_or_clearly_rejected(self):
        """مدیر روی گوشی با کیبورد فارسی تایپ می‌کند؛ نباید دچار خطای گیج‌کننده شود."""
        self.login(self.admin)
        r = self.client.post(reverse("dashboard:users_create"),
                             user_data(username="fa1", phone="۰۹۱۲۱۲۳۴۵۶۷", password1="", password2=""))
        self.assertEqual(r.status_code, 302, "شمارهٔ فارسی‌رقم رد شد؛ مدیر باید دوباره با ارقام انگلیسی بنویسد")


class OwnershipTests(BaseTestCase):
    def setUp(self):
        super().setUp()
        self.a = staff("sa", perms=("news", "webinars"))
        self.b = staff("sb", perms=("news", "webinars"))
        self.theirs = self.news(1, status=PublishStatus.DRAFT, published_at=None, created_by=self.b)
        self.mine = self.news(2, status=PublishStatus.DRAFT, published_at=None, created_by=self.a)

    def test_cannot_open_edit_preview_delete_or_act_on_others(self):
        self.login(self.a)
        pk = self.theirs.pk
        for url in (f"/dashboard/news/{pk}/edit/", f"/dashboard/news/{pk}/preview/", f"/dashboard/news/{pk}/delete/"):
            self.assertEqual(self.client.get(url).status_code, 404, url)
        self.assertEqual(self.client.post(f"/dashboard/news/{pk}/edit/", news_post("هک")).status_code, 404)
        self.assertEqual(self.client.post(f"/dashboard/news/{pk}/delete/", {"mode": "trash"}).status_code, 404)
        self.assertEqual(self.client.post(f"/dashboard/news/{pk}/delete/", {"mode": "purge"}).status_code, 404)
        self.assertEqual(self.client.post(f"/dashboard/news/{pk}/publish/").status_code, 403)
        self.theirs.refresh_from_db()
        self.assertEqual((self.theirs.title, self.theirs.status), ("خبر 1", PublishStatus.DRAFT))
        self.assertIsNone(self.theirs.deleted_at)

    def test_list_never_shows_others_items(self):
        self.login(self.a)
        r = self.client.get("/dashboard/news/")
        titles = [row["obj"].title for row in r.context["rows"]]
        self.assertIn(self.mine.title, titles)
        self.assertNotIn(self.theirs.title, titles)
        r = self.client.get(f"/dashboard/news/?creator={self.b.pk}")  # فیلتر ثبت‌کننده فقط برای مدیر
        self.assertNotIn(self.theirs.title, [row["obj"].title for row in r.context["rows"]])

    def test_bulk_actions_ignore_others_ids(self):
        self.login(self.a)
        ids = [self.mine.pk, self.theirs.pk]
        self.client.post("/dashboard/news/bulk/", {"action": "delete", "ids": ids})
        self.mine.refresh_from_db(); self.theirs.refresh_from_db()
        self.assertIsNotNone(self.mine.deleted_at)
        self.assertIsNone(self.theirs.deleted_at)
        self.theirs.status = PublishStatus.DRAFT
        self.client.post("/dashboard/news/bulk/", {"action": "review", "ids": ids})
        self.theirs.refresh_from_db()
        self.assertEqual(self.theirs.status, PublishStatus.DRAFT)

    def test_cannot_edit_own_item_after_admin_publishes_it(self):
        self.login(self.a)
        self.mine.status = PublishStatus.PUBLISHED; self.mine.published_at = past(); self.mine.save()
        self.assertEqual(self.client.get(f"/dashboard/news/{self.mine.pk}/edit/").status_code, 403)
        self.assertEqual(self.client.post(f"/dashboard/news/{self.mine.pk}/edit/", news_post("تغییر پنهانی")).status_code, 403)
        self.assertEqual(self.client.get(f"/dashboard/news/{self.mine.pk}/delete/").status_code, 403)
        self.mine.refresh_from_db()
        self.assertEqual(self.mine.title, "خبر 2")

    def test_forged_fields_on_create_are_ignored(self):
        self.login(self.a)
        r = self.client.post("/dashboard/news/create/", news_post(
            "جعلی", created_by=self.admin.pk, updated_by=self.admin.pk, is_featured="on", is_pinned="on",
            visibility="members", published_at="2020-01-01 10:00", view_count=99999, deleted_at="2020-01-01"))
        self.assertEqual(r.status_code, 302)
        n = News.objects.get(title="جعلی")
        self.assertEqual(n.created_by, self.a)
        self.assertEqual(n.status, PublishStatus.DRAFT)
        self.assertFalse(n.is_featured or n.is_pinned)
        self.assertEqual(n.view_count, 0)
        self.assertIsNone(n.deleted_at)

    def test_forged_status_on_edit_is_rejected_and_slug_locked(self):
        self.login(self.a)
        r = self.client.post(f"/dashboard/news/{self.mine.pk}/edit/", news_post("خبر 2", status="published", slug="hijacked"))
        self.assertEqual(r.status_code, 400)
        r = self.client.post(f"/dashboard/news/{self.mine.pk}/edit/", news_post("خبر 2", status="review", slug="hijacked"))
        self.assertEqual(r.status_code, 302)
        self.mine.refresh_from_db()
        self.assertNotEqual(self.mine.slug, "hijacked")
        self.assertEqual(self.mine.status, PublishStatus.REVIEW)

    def test_author_can_delete_own_draft_but_what_about_in_review(self):
        """مستندسازی رفتار: نویسنده فقط پیش‌نویسِ خودش را حذف می‌کند، نه «در انتظار تأیید» را."""
        self.login(self.a)
        self.mine.status = PublishStatus.REVIEW; self.mine.save()
        self.assertEqual(self.client.get(f"/dashboard/news/{self.mine.pk}/delete/").status_code, 403)

    def test_admin_can_edit_and_delete_everything(self):
        self.login(self.admin)
        self.assertEqual(self.client.get(f"/dashboard/news/{self.theirs.pk}/edit/").status_code, 200)
        r = self.client.post(f"/dashboard/news/{self.theirs.pk}/delete/", {"mode": "trash"})
        self.assertEqual(r.status_code, 302)

    def test_ownership_holds_for_webinars_too(self):
        w = self.webinar(1, status=PublishStatus.DRAFT, published_at=None, created_by=self.b)
        self.login(self.a)
        self.assertEqual(self.client.get(f"/dashboard/webinars/{w.pk}/edit/").status_code, 404)

    def test_revoked_module_blocks_existing_own_items(self):
        self.a.module_perms = ["webinars"]; self.a.save()
        self.login(self.a)
        self.assertEqual(self.client.get(f"/dashboard/news/{self.mine.pk}/edit/").status_code, 403)


class GroupPageScopeTests(BaseTestCase):
    def test_head_can_edit_any_group_but_not_create_or_delete(self):
        self.login(self.head)
        self.assertEqual(self.client.get(f"/dashboard/educational-groups/{self.group_b.pk}/edit/").status_code, 200)
        self.assertEqual(self.client.get("/dashboard/educational-groups/create/").status_code, 403)
        self.assertEqual(self.client.get(f"/dashboard/educational-groups/{self.group_b.pk}/delete/").status_code, 403)

    def test_head_with_direct_publish_can_archive_any_group(self):
        """رفتار فعلی: «انتشار مستقیم» + تیک گروه‌ها یعنی بایگانیِ صفحهٔ هر گروه (فقط ثبت می‌شود)."""
        self.head.can_publish = True; self.head.save()
        self.login(self.head)
        r = self.client.post(f"/dashboard/educational-groups/{self.group_b.pk}/archive/")
        self.group_b.refresh_from_db()
        self.assertEqual((r.status_code, self.group_b.status), (302, PublishStatus.ARCHIVED))


class DoubleSubmitTests(BaseTestCase):
    def test_two_identical_creates_from_server_view(self):
        """اگر مرورگر دو بار بفرستد (قفل JS کار نکند)، سرور چه می‌کند؟"""
        t = staff("dbl", perms=("news",))
        self.login(t)
        r1 = self.client.post("/dashboard/news/create/", news_post("خبر دوبل"))
        r2 = self.client.post("/dashboard/news/create/", news_post("خبر دوبل"))
        self.assertEqual((r1.status_code, r2.status_code), (302, 302), (r1.status_code, r2.status_code))
        self.assertEqual(News.objects.filter(title="خبر دوبل").count(), 1,
                         "دو رکورد ساخته شد: سرور جلوی ارسال تکراری را نمی‌گیرد")

    def test_publish_twice_is_idempotent(self):
        n = self.news(3, status=PublishStatus.DRAFT, published_at=None, created_by=self.admin)
        self.login(self.admin)
        self.client.post(f"/dashboard/news/{n.pk}/publish/")
        n.refresh_from_db(); first = n.published_at
        self.client.post(f"/dashboard/news/{n.pk}/publish/")
        n.refresh_from_db()
        self.assertEqual(n.published_at, first)
        self.assertEqual(News.objects.filter(pk=n.pk).count(), 1)

    def test_bulk_publish_twice_reports_nothing_to_do(self):
        n = self.news(4, status=PublishStatus.DRAFT, published_at=None, created_by=self.admin)
        self.login(self.admin)
        self.client.post("/dashboard/news/bulk/", {"action": "publish", "ids": [n.pk]})
        r = self.client.post("/dashboard/news/bulk/", {"action": "publish", "ids": [n.pk]}, follow=True)
        self.assertEqual(r.status_code, 200)

    def test_double_user_create_makes_one_user(self):
        self.login(self.admin)
        self.client.post(reverse("dashboard:users_create"), user_data(username="once"))
        r = self.client.post(reverse("dashboard:users_create"), user_data(username="once"))
        self.assertEqual(r.status_code, 400)
        self.assertEqual(User.objects.filter(username="once").count(), 1)

    def test_user_form_has_double_click_lock_in_js(self):
        import pathlib
        js = pathlib.Path("static/js/user-perms.js").read_text(encoding="utf-8")
        self.assertIn("submit", js, "فرم ساخت کاربر قفل ارسال دوباره ندارد")


class CsrfTests(BaseTestCase):
    def test_state_changing_endpoints_require_csrf(self):
        n = self.news(5, status=PublishStatus.DRAFT, published_at=None, created_by=self.admin)
        c = Client(enforce_csrf_checks=True); c.force_login(self.admin)
        for url, data in ((f"/dashboard/news/{n.pk}/publish/", {}), (f"/dashboard/news/{n.pk}/delete/", {"mode": "trash"}),
                          ("/dashboard/news/bulk/", {"action": "delete", "ids": [n.pk]}),
                          (reverse("dashboard:users_bulk"), {"action": "deactivate", "ids": [self.author1.pk]}),
                          (reverse("dashboard:users_create"), user_data(username="csrf1"))):
            self.assertEqual(c.post(url, data).status_code, 403, url)
        self.assertFalse(User.objects.filter(username="csrf1").exists())

    def test_logout_is_post_only(self):
        self.login(self.admin)
        self.assertEqual(self.client.get(reverse("accounts:logout")).status_code, 405)


class XssTests(BaseTestCase):
    def test_script_in_body_and_title_is_neutralised(self):
        t = staff("xss1", perms=("news",), title='<img src=x onerror=alert(1)>')
        self.login(t)
        r = self.client.post("/dashboard/news/create/", news_post('<script>alert(1)</script>عنوان', body='<p>ok</p><script>alert(2)</script><img src=x onerror=alert(3)>'))
        self.assertEqual(r.status_code, 302)
        n = News.objects.get(created_by=t)
        self.assertNotIn("<script", n.body.lower())
        self.assertNotIn("onerror", n.body.lower())
        self.login(self.admin)
        for url in ("/dashboard/news/", "/dashboard/users/", f"/dashboard/news/{n.pk}/edit/", "/dashboard/"):
            html = self.client.get(url).content.decode()
            self.assertNotIn("<script>alert(1)", html, url)
            self.assertNotIn("<img src=x onerror", html, url)


class SmsLoginRulesTests(BaseTestCase):
    def setUp(self):
        super().setUp()
        cfg = SmsSettings.load()
        cfg.enabled, cfg.template_id, cfg.api_key = True, 1234, "A" * 24
        cfg.save()
        self.sms_user = User.objects.create_user("smsonly", role=Role.STAFF, module_perms=["news"], phone="09121112222",
                                                 first_name="پ", last_name="ی")
        self.sms_user.set_unusable_password(); self.sms_user.save()
        self.pw_staff = User.objects.create_user("pwstaff", password=PW, role=Role.STAFF, module_perms=["news"], phone="09123334444")
        self.pw_admin = User.objects.create_user("pwadmin", password=PW, role=Role.ADMIN, phone="09125556666")

    def _code_for(self, phone):
        with mock.patch("apps.sms.client.send_verify") as sent:
            self.client.post(reverse("accounts:sms_login"), {"phone": phone})
        return sent.call_args.args[-1] if sent.called else None

    def test_passwordless_staff_logs_in_with_sms_and_lands_in_dashboard(self):
        code = self._code_for("09121112222")
        self.assertTrue(code)
        r = self.client.post(reverse("accounts:sms_verify"), {"code": code})
        self.assertRedirects(r, reverse("dashboard:home"), fetch_redirect_response=False)
        self.assertEqual(self.client.get("/dashboard/news/").status_code, 200)
        self.assertEqual(self.client.get("/dashboard/users/").status_code, 403)

    def test_password_account_cannot_use_sms_by_default(self):
        self.assertIsNone(self._code_for("09123334444"))
        cache.clear()
        self.assertIsNone(self._code_for("09125556666"))   # مدیر با گذرواژه هم نه

    def test_unknown_number_gets_same_response_shape(self):
        r = self.client.post(reverse("accounts:sms_login"), {"phone": "09100000000"})
        self.assertRedirects(r, reverse("accounts:sms_verify"), fetch_redirect_response=False)

    def test_wrong_code_five_times_locks_that_code(self):
        code = self._code_for("09121112222")
        wrong = "000000" if code != "000000" else "111111"
        for _ in range(5):
            self.client.post(reverse("accounts:sms_verify"), {"code": wrong})
        r = self.client.post(reverse("accounts:sms_verify"), {"code": code})
        self.assertNotEqual(r.status_code, 302, "کد درست بعد از ۵ حدس غلط هم پذیرفته شد")

    def test_code_is_single_use(self):
        code = self._code_for("09121112222")
        self.client.post(reverse("accounts:sms_verify"), {"code": code})
        c2 = Client()
        s = c2.session; s["sms_login_phone"] = "09121112222"; s.save()
        r = c2.post(reverse("accounts:sms_verify"), {"code": code})
        self.assertEqual(r.status_code, 200)

    def test_deactivated_user_cannot_login_by_sms(self):
        self.sms_user.is_active = False; self.sms_user.save()
        self.assertIsNone(self._code_for("09121112222"))

    def test_phone_formats_are_normalised(self):
        for raw in ("+989121112222", "9121112222", "۰۹۱۲۱۱۱۲۲۲۲", "0098 912 111 2222"):
            cache.clear()
            self.assertTrue(self._code_for(raw), raw)

    def test_resend_cooldown_enforced_server_side(self):
        self._code_for("09121112222")
        with mock.patch("apps.sms.client.send_verify") as sent:
            self.client.post(reverse("accounts:sms_resend"))
        self.assertFalse(sent.called)

    def test_code_hash_not_plaintext(self):
        code = self._code_for("09121112222")
        self.assertNotIn(code, LoginCode.objects.get().code_hash)

    def test_open_redirect_blocked_on_password_login(self):
        c = Client()
        r = c.post(reverse("accounts:login") + "?next=https://evil.example/x", {"username": "pwstaff", "password": PW})
        self.assertNotIn("evil.example", r["Location"])


class PublicSurfaceTests(BaseTestCase):
    def test_drafts_and_trashed_items_are_not_public(self):
        d = self.news(6, status=PublishStatus.DRAFT, published_at=None, title="پیش‌نویس محرمانه")
        self.assertEqual(self.client.get(d.get_absolute_url()).status_code, 404)
        self.assertNotContains(self.client.get("/news/"), "پیش‌نویس محرمانه")
        self.assertNotContains(self.client.get("/search/?q=محرمانه"), "پیش‌نویس محرمانه")

    def test_register_and_dashboard_closed_to_anonymous(self):
        self.assertEqual(self.client.get("/accounts/register/").status_code, 404)
        self.assertEqual(self.client.post("/accounts/register/", {"username": "x"}).status_code, 404)
        self.assertEqual(self.client.get("/dashboard/").status_code, 302)

    def test_legacy_viewer_account_gets_nothing(self):
        self.login(self.viewer)
        for url in ("/dashboard/", "/dashboard/news/", "/dashboard/news/create/", "/dashboard/password/"):
            self.assertEqual(self.client.get(url).status_code, 403, url)
        r = self.client.post("/dashboard/editor/upload-image/", {})
        self.assertEqual(r.status_code, 403)
