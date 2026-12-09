from django.conf import settings
from django.test import TestCase, override_settings

from .models import Role, User


def _with_registration(on):
    cfg = {k: (dict(v) if hasattr(v, "items") else v) for k, v in settings.SITE_CONFIG.items()}
    cfg["features"] = {**cfg["features"], "user_registration": on}
    return cfg


class UserRoleTests(TestCase):
    def test_default_user_is_viewer_without_panel_access(self):
        u = User.objects.create_user("viewer1", password="x" * 12)
        self.assertEqual(u.role, Role.VIEWER)
        self.assertFalse(u.is_staff or u.is_superuser or u.has_panel_access)

    def test_admin_role_grants_panel_access(self):
        u = User.objects.create_user("boss", password="x" * 12, role=Role.ADMIN)
        self.assertTrue(u.is_staff and u.is_superuser and u.has_panel_access)

    def test_createsuperuser_gets_admin_role(self):
        u = User.objects.create_superuser("root", "r@x.ir", "x" * 12)
        self.assertEqual(u.role, Role.ADMIN)

    def test_demoting_to_viewer_removes_flags(self):
        u = User.objects.create_user("boss2", password="x" * 12, role=Role.ADMIN)
        u.role = Role.VIEWER
        u.is_staff = u.is_superuser = True  # تلاش برای دور زدن
        u.save()
        u.refresh_from_db()
        self.assertFalse(u.is_staff or u.is_superuser)

    def test_staff_gets_dashboard_only_for_ticked_modules(self):
        u = User.objects.create_user("st1", password="x" * 12, role=Role.STAFF, module_perms=["news"])
        self.assertTrue(u.has_dashboard_access and not u.has_panel_access and not u.is_staff)
        self.assertTrue(u.can_use_module("news"))
        self.assertFalse(u.can_use_module("webinars"))
        u.is_active = False
        self.assertFalse(u.can_use_module("news") or u.has_dashboard_access)

    def test_blank_phone_is_stored_as_null(self):
        a = User.objects.create_user("a", password="x" * 12, phone="")
        b = User.objects.create_user("b", password="x" * 12, phone="")
        self.assertIsNone(a.phone)
        self.assertIsNone(b.phone)  # بدون خطای یکتایی


class AuthViewsTests(TestCase):
    def setUp(self):
        from django.core.cache import cache
        cache.clear()

    @override_settings(SITE_CONFIG=_with_registration(True))
    def test_register_creates_viewer_even_if_role_posted(self):
        resp = self.client.post("/accounts/register/", {
            "username": "newbie", "password1": "Str0ng-pass-99x", "password2": "Str0ng-pass-99x",
            "first_name": "ا", "last_name": "ب", "phone": "", "role": "admin", "is_superuser": "on", "is_staff": "on",
        })
        self.assertEqual(resp.status_code, 302)
        u = User.objects.get(username="newbie")
        self.assertEqual(u.role, Role.VIEWER)
        self.assertFalse(u.is_staff or u.is_superuser)

    def test_registration_is_closed_by_default(self):
        """بیننده‌ها حساب ندارند؛ ثبت‌نام عمومی پیش‌فرض بسته است و همکاران را مدیر می‌سازد."""
        self.assertEqual(self.client.get("/accounts/register/").status_code, 404)
        self.assertEqual(self.client.post("/accounts/register/", {"username": "z"}).status_code, 404)

    @override_settings(SITE_CONFIG=_with_registration(True))
    def test_weak_password_rejected(self):
        resp = self.client.post("/accounts/register/", {"username": "x1", "password1": "12345678", "password2": "12345678"})
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(User.objects.filter(username="x1").exists())

    def test_login_and_logout_post_only(self):
        User.objects.create_user("u1", password="Str0ng-pass-99x")
        self.assertEqual(self.client.post("/accounts/login/", {"username": "u1", "password": "Str0ng-pass-99x"}).status_code, 302)
        self.assertEqual(self.client.get("/accounts/logout/").status_code, 405)
        self.assertEqual(self.client.post("/accounts/logout/").status_code, 302)

    def test_login_rate_limited(self):
        for _ in range(10):
            self.client.post("/accounts/login/", {"username": "nobody", "password": "bad"})
        self.assertEqual(self.client.post("/accounts/login/", {"username": "nobody", "password": "bad"}).status_code, 429)

    def test_open_redirect_blocked(self):
        User.objects.create_user("u2", password="Str0ng-pass-99x")
        resp = self.client.post("/accounts/login/?next=https://evil.example/", {"username": "u2", "password": "Str0ng-pass-99x"})
        self.assertNotIn("evil.example", resp["Location"])
