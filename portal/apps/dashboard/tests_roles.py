"""آزمون‌های سیستم دسترسیِ تیک‌خور: مدیر کاربر می‌سازد، بخش‌های مجاز را تیک می‌زند؛ ورود با گذرواژه یا فقط پیامک."""
from django.urls import reverse

from apps.accounts.models import Role, User
from apps.core.models import PublishStatus
from apps.core.testing import PW, BaseTestCase, mgmt
from apps.news.models import News

from .forms import UserForm
from .registry import REGISTRY, assignable_modules
from .tests import news_post


def user_data(**kw):
    data = {"first_name": "علی", "last_name": "رضایی", "username": "teacher1", "phone": "", "email": "",
            "title": "سرگروه شیمی", "role": "staff", "module_perms": ["news", "webinars"], "is_active": "on",
            "password1": "Zx9-strong-pass-77", "password2": "Zx9-strong-pass-77"}
    data.update(kw)
    return {k: v for k, v in data.items() if v is not None}


class PermissionTickFormTests(BaseTestCase):
    def test_assignable_modules_exclude_admin_only_and_include_content(self):
        keys = {m.key for m in assignable_modules()}
        self.assertTrue({"news", "webinars", "question-bank", "educational-content", "educational-groups"} <= keys)
        self.assertNotIn("pages", keys)           # صفحه‌های ثابت فقط مدیر
        self.assertNotIn("organizations", keys)   # دبیرخانه‌ها فقط مدیر

    def test_form_page_has_checkboxes_select_all_and_help(self):
        self.login(self.admin)
        r = self.client.get(reverse("dashboard:users_create"))
        self.assertContains(r, "data-perm-all")
        self.assertContains(r, "data-perm-none")
        self.assertContains(r, 'name="module_perms" value="news"')
        self.assertContains(r, "ورود با کد پیامکی")   # متن راهنمای ورود بدون گذرواژه
        self.assertContains(r, "انتشار مستقیم")

    def test_admin_creates_staff_with_ticks_and_title(self):
        self.login(self.admin)
        r = self.client.post(reverse("dashboard:users_create"), user_data())
        self.assertEqual(r.status_code, 302)
        u = User.objects.get(username="teacher1")
        self.assertEqual((u.role, u.title, sorted(u.module_perms)), (Role.STAFF, "سرگروه شیمی", ["news", "webinars"]))
        self.assertFalse(u.can_publish)
        self.assertTrue(u.check_password("Zx9-strong-pass-77"))

    def test_ticks_can_be_edited_later_and_cleared(self):
        self.login(self.admin)
        self.client.post(reverse("dashboard:users_create"), user_data())
        u = User.objects.get(username="teacher1")
        r = self.client.post(reverse("dashboard:users_edit", args=[u.pk]),
                             user_data(module_perms=["reports"], can_publish="on", password1="", password2=""))
        self.assertEqual(r.status_code, 302)
        u.refresh_from_db()
        self.assertEqual((u.module_perms, u.can_publish), (["reports"], True))
        self.assertTrue(u.check_password("Zx9-strong-pass-77"))  # گذرواژهٔ خالی = بدون تغییر

    def test_staff_requires_at_least_one_tick(self):
        self.login(self.admin)
        r = self.client.post(reverse("dashboard:users_create"), user_data(module_perms=[]))
        self.assertEqual(r.status_code, 400)
        self.assertContains(r, "حداقل یک بخش", status_code=400)

    def test_forged_keys_are_rejected(self):
        """کلید ناشناخته یا بخش فقط‌مدیر (جعل در POST) پذیرفته نمی‌شود."""
        for bad in ("pages", "organizations", "hack"):
            form = UserForm(user_data(module_perms=["news", bad]), acting_user=self.admin)
            self.assertFalse(form.is_valid(), bad)
            self.assertIn("module_perms", form.errors)

    def test_admin_role_clears_ticks_and_needs_password(self):
        form = UserForm(user_data(role="admin"), acting_user=self.admin)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual((form.cleaned_data["module_perms"], form.cleaned_data["can_publish"]), ([], False))
        form = UserForm(user_data(role="admin", password1="", password2="", phone="09121234567"), acting_user=self.admin)
        self.assertFalse(form.is_valid())
        self.assertIn("password1", form.errors)

    def test_names_are_required(self):
        form = UserForm(user_data(first_name="", last_name=""), acting_user=self.admin)
        self.assertFalse(form.is_valid())
        self.assertTrue({"first_name", "last_name"} <= set(form.errors))


class PhoneOnlyUserTests(BaseTestCase):
    def test_no_password_with_phone_creates_sms_only_user(self):
        self.login(self.admin)
        r = self.client.post(reverse("dashboard:users_create"), user_data(password1="", password2="", phone="09121234567"))
        self.assertEqual(r.status_code, 302)
        u = User.objects.get(username="teacher1")
        self.assertFalse(u.has_usable_password())
        self.assertEqual(u.login_method_label, "پیامک")

    def test_no_password_and_no_phone_is_rejected(self):
        self.login(self.admin)
        r = self.client.post(reverse("dashboard:users_create"), user_data(password1="", password2="", phone=""))
        self.assertEqual(r.status_code, 400)
        self.assertFalse(User.objects.filter(username="teacher1").exists())

    def test_clear_password_switches_existing_user_to_sms(self):
        self.login(self.admin)
        u = User.objects.create_user("t2", password=PW, phone="09127654321", role=Role.STAFF, module_perms=["news"],
                                     first_name="ب", last_name="ج")
        r = self.client.post(reverse("dashboard:users_edit", args=[u.pk]),
                             user_data(username="t2", phone="09127654321", clear_password="on", password1="", password2=""))
        self.assertEqual(r.status_code, 302)
        u.refresh_from_db()
        self.assertFalse(u.has_usable_password())

    def test_clear_password_not_allowed_for_admin(self):
        u = User.objects.create_user("boss2", password=PW, phone="09127654322", role=Role.ADMIN, first_name="م", last_name="د")
        form = UserForm(user_data(username="boss2", role="admin", phone="09127654322", clear_password="on",
                                  password1="", password2=""), instance=u, acting_user=self.admin)
        self.assertFalse(form.is_valid())
        self.assertIn("clear_password", form.errors)


class AccessByTicksTests(BaseTestCase):
    def setUp(self):
        super().setUp()
        self.t = User.objects.create_user("only_news", password=PW, role=Role.STAFF, module_perms=["news"])

    def test_only_ticked_modules_are_reachable(self):
        self.login(self.t)
        self.assertEqual(self.client.get("/dashboard/news/").status_code, 200)
        for url in ("/dashboard/webinars/", "/dashboard/question-bank/", "/dashboard/pages/", "/dashboard/organizations/",
                    "/dashboard/users/", "/dashboard/analytics/"):
            self.assertEqual(self.client.get(url).status_code, 403, url)

    def test_nav_lists_only_ticked_modules(self):
        self.login(self.t)
        mods = [m.key for m in self.client.get("/dashboard/").context["nav_modules"]]
        self.assertEqual(mods, ["news"])

    def test_removing_a_tick_takes_effect_immediately(self):
        self.login(self.t)
        self.assertEqual(self.client.get("/dashboard/news/").status_code, 200)
        self.t.module_perms = []
        self.t.save()
        self.assertEqual(self.client.get("/dashboard/news/").status_code, 403)

    def test_deactivated_staff_is_locked_out(self):
        self.login(self.t)
        self.t.is_active = False
        self.t.save()
        self.assertNotEqual(self.client.get("/dashboard/news/").status_code, 200)

    def test_ticked_module_with_forged_admin_scope_key_does_not_grant_admin_module(self):
        self.t.module_perms = ["news", "pages", "organizations"]
        self.t.save()
        self.login(self.t)
        self.assertEqual(self.client.get("/dashboard/pages/").status_code, 403)
        self.assertEqual(self.client.get("/dashboard/organizations/").status_code, 403)

    def test_public_viewer_without_account_sees_public_pages_and_cannot_enter_panel(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertEqual(self.client.get("/news/").status_code, 200)
        self.assertEqual(self.client.get("/dashboard/").status_code, 302)  # به صفحهٔ ورود
        self.assertEqual(self.client.get("/accounts/register/").status_code, 404)

    def test_legacy_viewer_account_has_no_panel(self):
        self.login(self.viewer)
        self.assertEqual(self.client.get("/dashboard/").status_code, 403)


class PublishRightTests(BaseTestCase):
    def setUp(self):
        super().setUp()
        self.plain = User.objects.create_user("plain", password=PW, role=Role.STAFF, module_perms=["news"])
        self.pub = User.objects.create_user("pubber", password=PW, role=Role.STAFF, module_perms=["news"], can_publish=True)

    def test_without_publish_right_status_is_draft_only(self):
        self.login(self.plain)
        r = self.client.post("/dashboard/news/create/", news_post("بدون حق", status="published"))
        self.assertEqual(r.status_code, 400)
        r = self.client.post("/dashboard/news/create/", news_post("پیش‌نویس", status="draft"))
        self.assertEqual(r.status_code, 302)
        self.assertEqual(News.objects.get(title="پیش‌نویس").status, PublishStatus.DRAFT)

    def test_with_publish_right_can_publish_own_content(self):
        self.login(self.pub)
        r = self.client.post("/dashboard/news/create/", news_post("منتشر شد", status="published"))
        self.assertEqual(r.status_code, 302)
        n = News.objects.get(title="منتشر شد")
        self.assertEqual((n.status, n.created_by), (PublishStatus.PUBLISHED, self.pub))
        # و بعد از انتشار هم می‌تواند ویرایشش کند
        self.assertEqual(self.client.get(f"/dashboard/news/{n.pk}/edit/").status_code, 200)

    def test_publish_right_never_reaches_other_peoples_content(self):
        other = self.news(7, status=PublishStatus.DRAFT, published_at=None, created_by=self.admin)
        self.login(self.pub)
        self.assertEqual(self.client.post(f"/dashboard/news/{other.pk}/publish/").status_code, 404)
        other.refresh_from_db()
        self.assertEqual(other.status, PublishStatus.DRAFT)

    def test_plain_staff_cannot_use_publish_action(self):
        mine = self.news(8, status=PublishStatus.DRAFT, published_at=None, created_by=self.plain)
        self.login(self.plain)
        self.assertEqual(self.client.post(f"/dashboard/news/{mine.pk}/publish/").status_code, 403)
