from django.core.cache import cache
from django.test import TestCase

from .models import ContactMessage


class ContactTests(TestCase):
    def setUp(self):
        cache.clear()

    def data(self, **kw):
        return {"full_name": "علی", "email": "a@b.ir", "phone": "", "subject": "سلام", "message": "متن", "website": "", **kw}

    def test_valid_submit_redirects_and_saves(self):
        resp = self.client.post("/contact/", self.data())
        self.assertRedirects(resp, "/contact/thanks/")   # PRG
        m = ContactMessage.objects.get()
        self.assertEqual(m.status, "new")
        self.assertTrue(m.ip_address)

    def test_honeypot_silently_ignored(self):
        resp = self.client.post("/contact/", self.data(website="http://spam"))
        self.assertRedirects(resp, "/contact/thanks/")
        self.assertFalse(ContactMessage.objects.exists())

    def test_needs_email_or_phone(self):
        resp = self.client.post("/contact/", self.data(email=""))
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(ContactMessage.objects.exists())

    def test_bad_phone_rejected(self):
        self.assertFalse(ContactMessage.objects.exists())
        resp = self.client.post("/contact/", self.data(phone="123"))
        self.assertEqual(resp.status_code, 200)

    def test_rate_limited_after_five(self):
        for _ in range(5):
            self.assertEqual(self.client.post("/contact/", self.data()).status_code, 302)
        resp = self.client.post("/contact/", self.data())
        self.assertEqual(resp.status_code, 429)
        self.assertIn("Retry-After", resp)
        self.assertEqual(ContactMessage.objects.count(), 5)

    def test_get_is_not_limited(self):
        for _ in range(10):
            self.assertEqual(self.client.get("/contact/").status_code, 200)

    def test_xss_message_is_escaped_in_dashboard(self):
        from apps.accounts.models import Role, User
        ContactMessage.objects.create(full_name="x", email="a@b.ir", subject="s", message="<script>alert(1)</script>")
        admin = User.objects.create_user("adm", password="S3cure-pass-123", role=Role.ADMIN)
        self.client.force_login(admin)
        pk = ContactMessage.objects.get().pk
        html = self.client.get(f"/dashboard/contact-messages/{pk}/").content.decode()
        self.assertNotIn("<script>alert(1)", html)
