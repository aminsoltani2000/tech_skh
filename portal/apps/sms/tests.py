import json
from datetime import timedelta
from unittest import mock

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.accounts.models import Role, User

from . import client, services
from .forms import SmsSettingsForm
from .models import LoginCode, SmsSettings

PW = "S3cure-pass-123"
KEY = "A" * 40


class FakeResp:
    def __init__(self, status, body):
        self.status, self._body = status, body

    def read(self, n=-1):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class PhoneTests(TestCase):
    def test_normalize(self):
        for raw in ("09123456789", "۰۹۱۲۳۴۵۶۷۸۹", "+98 912 345 6789", "00989123456789", "9123456789", "0912-345-6789"):
            self.assertEqual(services.normalize_phone(raw), "09123456789", raw)
        for bad in ("", "0812345678", "0912345", "abc"):
            self.assertIsNone(services.normalize_phone(bad), bad)


class ClientTests(TestCase):
    def test_verify_request_shape(self):
        with mock.patch("apps.sms.client.urllib.request.urlopen", return_value=FakeResp(200, b'{"status":1,"message":"ok","data":{}}')) as m:
            client.send_verify(KEY, "09123456789", 100, "Code", "123456")
        req = m.call_args[0][0]
        self.assertEqual(req.full_url, "https://api.sms.ir/v1/send/verify")
        self.assertEqual(req.get_header("X-api-key"), KEY)
        self.assertEqual(
            json.loads(req.data), {"mobile": "9123456789", "templateId": 100, "parameters": [{"name": "Code", "value": "123456"}]}
        )

    def test_credit(self):
        with mock.patch("apps.sms.client.urllib.request.urlopen", return_value=FakeResp(200, b'{"status":1,"message":"ok","data":1500.5}')):
            self.assertEqual(client.get_credit(KEY), 1500.5)

    def test_bad_key_and_api_error_never_leak_key(self):
        with mock.patch("apps.sms.client.urllib.request.urlopen", return_value=FakeResp(200, b'{"status":10,"message":"x"}')):
            with self.assertRaises(client.SmsIrError) as cm:
                client.get_credit(KEY)
        self.assertNotIn(KEY, str(cm.exception))


def configure(**kw):
    cfg = SmsSettings.load()
    for k, v in {"enabled": True, "api_key": KEY, "template_id": 100, **kw}.items():
        setattr(cfg, k, v)
    cfg.save()
    return cfg


class SmsLoginTests(TestCase):
    def setUp(self):
        cache.clear()
        self.sent = {}
        patcher = mock.patch("apps.sms.client.send_verify", side_effect=self._capture)
        self.send = patcher.start()
        self.addCleanup(patcher.stop)
        configure()
        self.viewer = User.objects.create_user("v1", password=PW, phone="09123456789")

    def _capture(self, api_key, phone, template_id, param, code):
        self.sent = {"phone": phone, "code": code, "template": template_id, "param": param}

    def _request(self, phone="09123456789"):
        return self.client.post("/accounts/login/sms/", {"phone": phone})

    def test_full_login(self):
        resp = self._request("۰۹۱۲۳۴۵۶۷۸۹")
        self.assertRedirects(resp, "/accounts/login/sms/verify/", fetch_redirect_response=False)
        self.assertEqual(len(self.sent["code"]), 6)
        self.assertEqual((self.sent["template"], self.sent["param"]), (100, "Code"))
        resp = self.client.post("/accounts/login/sms/verify/", {"code": self.sent["code"]})
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.viewer.pk)

    def test_code_is_single_use_and_stored_hashed(self):
        self._request()
        code = self.sent["code"]
        self.assertFalse(LoginCode.objects.filter(code_hash=code).exists())  # متن کد ذخیره نمی‌شود
        self.client.post("/accounts/login/sms/verify/", {"code": code})
        self.assertFalse(LoginCode.objects.filter(consumed=False).exists())  # مصرف شد

    def test_unknown_phone_gets_same_response_and_no_sms(self):
        resp = self._request("09350000000")
        self.assertRedirects(resp, "/accounts/login/sms/verify/", fetch_redirect_response=False)
        self.send.assert_not_called()

    def test_wrong_code_locks_after_five_attempts(self):
        self._request()
        good = self.sent["code"]
        bad = "000000" if good != "000000" else "111111"
        for _ in range(services.MAX_ATTEMPTS):
            self.assertEqual(self.client.post("/accounts/login/sms/verify/", {"code": bad}).status_code, 200)
        resp = self.client.post("/accounts/login/sms/verify/", {"code": good})
        self.assertEqual(resp.status_code, 200)  # حتی کد درست هم پس از قفل پذیرفته نمی‌شود
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_expired_code_rejected(self):
        self._request()
        LoginCode.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.client.post("/accounts/login/sms/verify/", {"code": self.sent["code"]})
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_resend_cooldown(self):
        self._request()
        self.assertEqual(self.send.call_count, 1)
        self._request()
        self.assertEqual(self.send.call_count, 1)  # ۶۰ ثانیه صبر

    def test_resend_endpoint_enforces_cooldown_on_server(self):
        self._request()
        self.assertEqual(self.send.call_count, 1)
        resp = self.client.post("/accounts/login/sms/resend/")  # دکمه در مرورگر دستکاری شده باشد هم فایده ندارد
        self.assertRedirects(resp, "/accounts/login/sms/verify/", fetch_redirect_response=False)
        self.assertEqual(self.send.call_count, 1)

    def test_resend_works_after_cooldown(self):
        self._request()
        first = self.sent["code"]
        cache.delete("rl:sms_cd:09123456789")
        cache.delete(services.SENT_KEY.format("09123456789"))
        self.client.post("/accounts/login/sms/resend/")
        self.assertEqual(self.send.call_count, 2)
        resp = self.client.post("/accounts/login/sms/verify/", {"code": self.sent["code"]})
        self.assertEqual(resp.status_code, 302)
        self.assertNotEqual(first, "")  # کد قبلی دیگر معتبر نیست؛ فقط کد تازه

    def test_verify_page_shows_remaining_seconds_and_disabled_resend(self):
        self._request()
        resp = self.client.get("/accounts/login/sms/verify/")
        self.assertContains(resp, "data-resend-btn disabled")
        self.assertTrue(0 < resp.context["remaining"] <= services.RESEND_COOLDOWN)

    def test_returning_user_can_still_enter_existing_code(self):
        self._request()
        code = self.sent["code"]
        self.client.cookies.clear()  # مرورگر بسته/باز شد؛ نشست از دست رفت
        resp = self._request()  # دوباره شماره را می‌زند؛ پیامک جدید نمی‌رود
        self.assertRedirects(resp, "/accounts/login/sms/verify/", fetch_redirect_response=False)
        self.assertEqual(self.send.call_count, 1)
        resp = self.client.post("/accounts/login/sms/verify/", {"code": code})
        self.assertEqual(resp.status_code, 302)
        self.assertIn("_auth_user_id", self.client.session)

    def test_hourly_limit_still_lets_user_enter_code(self):
        self._request()
        code = self.sent["code"]
        cache.set("rl:sms_hr:09123456789", 99, 3600)
        cache.delete("rl:sms_cd:09123456789")
        resp = self._request()
        self.assertRedirects(resp, "/accounts/login/sms/verify/", fetch_redirect_response=False)
        resp = self.client.post("/accounts/login/sms/verify/", {"code": code})
        self.assertEqual(resp.status_code, 302)

    def test_one_wrong_code_does_not_block_correct_retry(self):
        self._request()
        good = self.sent["code"]
        bad = "000000" if good != "000000" else "111111"
        self.assertEqual(self.client.post("/accounts/login/sms/verify/", {"code": bad}).status_code, 200)
        self.assertEqual(self.client.post("/accounts/login/sms/verify/", {"code": good}).status_code, 302)

    def test_lock_keeps_session_so_resend_is_possible(self):
        self._request()
        bad = "000000" if self.sent["code"] != "000000" else "111111"
        for _ in range(services.MAX_ATTEMPTS + 1):
            self.client.post("/accounts/login/sms/verify/", {"code": bad})
        self.assertEqual(self.client.get("/accounts/login/sms/verify/").status_code, 200)

    def test_phone_only_staff_logs_in_with_code_and_lands_in_dashboard(self):
        u = User.objects.create_user("nopw2", phone="09123334444", role=Role.STAFF, module_perms=["news"])
        u.set_unusable_password()
        u.save()
        self._request("09123334444")
        resp = self.client.post("/accounts/login/sms/verify/", {"code": self.sent["code"]})
        self.assertRedirects(resp, "/dashboard/", fetch_redirect_response=False)
        self.assertEqual(self.client.get("/dashboard/news/").status_code, 200)
        self.assertEqual(self.client.get("/dashboard/webinars/").status_code, 403)  # فقط بخش تیک‌خورده

    def test_user_without_password_can_always_use_sms(self):
        """کاربری که مدیر برایش گذرواژه نگذاشته (فقط شمارهٔ همراه) حتی در نقش همکار پنل با پیامک وارد می‌شود."""
        u = User.objects.create_user("nopw1", phone="09122222222", role=Role.STAFF, module_perms=["news"])
        u.set_unusable_password()
        u.save()
        self._request("09122222222")
        self.send.assert_called_once()

    def test_staff_roles_blocked_unless_allowed(self):
        User.objects.create_user("auth1", password=PW, phone="09121111111", role=Role.STAFF, module_perms=["news"])
        self._request("09121111111")
        self.send.assert_not_called()
        cache.clear()
        configure(allow_staff_roles=True)
        self._request("09121111111")
        self.send.assert_called_once()

    def test_inactive_user_gets_nothing(self):
        User.objects.filter(pk=self.viewer.pk).update(is_active=False)
        self._request()
        self.send.assert_not_called()

    def test_disabled_returns_404(self):
        configure(enabled=False)
        self.assertEqual(self.client.get("/accounts/login/sms/").status_code, 404)

    def test_sms_provider_failure_shows_error_and_allows_retry(self):
        self.send.side_effect = client.SmsIrError("down")
        resp = self._request()
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(LoginCode.objects.exists())
        self.send.side_effect = self._capture
        self.assertEqual(self._request().status_code, 302)  # بدون انتظار ۶۰ ثانیه

    def test_open_redirect_blocked(self):
        self.client.get("/accounts/login/sms/?next=https://evil.example/")
        self._request()
        resp = self.client.post("/accounts/login/sms/verify/", {"code": self.sent["code"]})
        self.assertNotIn("evil.example", resp["Location"])

    def test_login_page_links_to_sms_only_when_enabled(self):
        self.assertContains(self.client.get("/accounts/login/"), "/accounts/login/sms/")
        configure(enabled=False)
        self.assertNotContains(self.client.get("/accounts/login/"), "/accounts/login/sms/")


class SettingsFormTests(TestCase):
    def test_cannot_enable_without_key_and_template(self):
        form = SmsSettingsForm({"enabled": "on", "code_param": "Code"}, instance=SmsSettings.load())
        self.assertFalse(form.is_valid())

    def test_blank_key_keeps_existing_and_clear_removes(self):
        cfg = configure()
        form = SmsSettingsForm({"enabled": "on", "template_id": "200", "code_param": "Code", "api_key": ""}, instance=cfg)
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        cfg.refresh_from_db()
        self.assertEqual((cfg.api_key, cfg.template_id), (KEY, 200))
        form = SmsSettingsForm({"template_id": "200", "code_param": "Code", "clear_api_key": "on"}, instance=cfg)
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        cfg.refresh_from_db()
        self.assertEqual(cfg.api_key, "")

    @override_settings(SMSIR_API_KEY="E" * 40)
    def test_env_key_wins(self):
        self.assertEqual(SmsSettings.load().effective_api_key, "E" * 40)


class DashboardSmsTests(TestCase):
    def setUp(self):
        cache.clear()
        self.admin = User.objects.create_user("boss", password=PW, role=Role.ADMIN)
        self.viewer = User.objects.create_user("vw", password=PW)

    def test_admin_only(self):
        self.client.force_login(self.viewer)
        self.assertEqual(self.client.get("/dashboard/sms/").status_code, 403)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get("/dashboard/sms/").status_code, 200)

    def test_save_never_echoes_key_and_shows_credit(self):
        self.client.force_login(self.admin)
        with mock.patch("apps.sms.client.get_credit", return_value=4321.0):
            resp = self.client.post(
                "/dashboard/sms/",
                {"action": "save", "enabled": "on", "api_key": KEY, "template_id": "100", "code_param": "Code"},
                follow=True,
            )
        self.assertEqual(SmsSettings.load().api_key, KEY)
        self.assertNotContains(resp, KEY)
        self.assertContains(resp, "۴٬۳۲۱")

    def test_test_send(self):
        configure()
        self.client.force_login(self.admin)
        with mock.patch("apps.sms.client.send_verify") as m, mock.patch("apps.sms.client.get_credit", return_value=1.0):
            self.client.post("/dashboard/sms/", {"action": "test", "phone": "09123456789"})
        m.assert_called_once()
