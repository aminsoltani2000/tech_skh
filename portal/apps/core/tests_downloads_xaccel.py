"""دانلود پیوست‌ها با X-Accel-Redirect (nginx فایل را می‌فرستد؛ Django فقط مجوز می‌دهد)."""
import os
from urllib.parse import quote

from django.core.files.base import ContentFile
from django.test import override_settings

from apps.core.models import Attachment, AttachmentKind, PublishStatus, Visibility
from apps.core.testing import BaseTestCase


@override_settings(USE_X_ACCEL_REDIRECT=True)
class XAccelDownloadTests(BaseTestCase):
    def _att(self, parent, **kw):
        a = Attachment(content_object=parent, kind=AttachmentKind.FILE, title="f", **kw)
        a.file.save("x.pdf", ContentFile(b"%PDF-1.4 test"), save=False)
        a.save()
        self.addCleanup(lambda: a.file.storage.delete(a.file.name) if a.file.name else None)
        return a

    def test_sends_internal_redirect_header_without_body(self):
        a = self._att(self.news(1))
        resp = self.client.get(f"/files/{a.pk}/")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp["X-Accel-Redirect"], "/protected-media/" + quote(a.file.name))
        self.assertEqual(resp.content, b"")  # بدنه را nginx می‌فرستد، نه Django

    def test_download_headers(self):
        a = self._att(self.news(1))
        resp = self.client.get(f"/files/{a.pk}/")
        self.assertTrue(resp["Content-Disposition"].startswith("attachment"))
        self.assertIn(".pdf", resp["Content-Disposition"])
        self.assertEqual(resp["Content-Type"], "application/pdf")
        self.assertEqual(resp["X-Content-Type-Options"], "nosniff")

    def test_counts_download(self):
        a = self._att(self.news(1))
        self.client.get(f"/files/{a.pk}/")
        a.refresh_from_db()
        self.assertEqual(a.download_count, 1)

    def test_members_only_still_blocked_for_anonymous(self):
        a = self._att(self.news(1, visibility=Visibility.MEMBERS))
        resp = self.client.get(f"/files/{a.pk}/")
        self.assertEqual(resp.status_code, 404)
        self.assertNotIn("X-Accel-Redirect", resp)
        self.login(self.viewer)
        self.assertEqual(self.client.get(f"/files/{a.pk}/").status_code, 200)

    def test_draft_parent_and_non_public_attachment_blocked(self):
        draft = self._att(self.news(1, status=PublishStatus.DRAFT))
        hidden = self._att(self.news(2), is_public=False)
        for a in (draft, hidden):
            resp = self.client.get(f"/files/{a.pk}/")
            self.assertEqual(resp.status_code, 404)
            self.assertNotIn("X-Accel-Redirect", resp)

    def test_missing_file_on_disk_is_404_and_not_counted(self):
        a = self._att(self.news(1))
        a.file.storage.delete(a.file.name)
        self.assertEqual(self.client.get(f"/files/{a.pk}/").status_code, 404)
        a.refresh_from_db()
        self.assertEqual(a.download_count, 0)

    def test_unusual_characters_in_name_are_url_quoted(self):
        a = self._att(self.news(1))
        new_name = os.path.join(os.path.dirname(a.file.name), "گزارش فایل.pdf")
        a.file.storage.save(new_name, ContentFile(b"%PDF-1.4"))
        self.addCleanup(a.file.storage.delete, new_name)
        Attachment.objects.filter(pk=a.pk).update(file=new_name)
        resp = self.client.get(f"/files/{a.pk}/")
        self.assertEqual(resp["X-Accel-Redirect"], "/protected-media/" + quote(new_name))
        self.assertNotIn(" ", resp["X-Accel-Redirect"])

    def test_external_link_still_redirects_and_counts(self):
        a = Attachment.objects.create(
            content_object=self.news(1), kind=AttachmentKind.LINK, title="l", external_url="https://example.com/doc"
        )
        resp = self.client.get(f"/files/{a.pk}/")
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(resp["Location"], "https://example.com/doc")
        self.assertNotIn("X-Accel-Redirect", resp)
        a.refresh_from_db()
        self.assertEqual(a.download_count, 1)


class DownloadSafetyTests(BaseTestCase):
    """در هر دو حالت (با/بدون X-Accel) نام فایلِ مشکوک هرگز سرو نمی‌شود."""

    def _att_with_name(self, name):
        a = Attachment.objects.create(content_object=self.news(1), kind=AttachmentKind.FILE, title="f")
        Attachment.objects.filter(pk=a.pk).update(file=name)
        return a

    def test_path_traversal_name_is_404_streaming_mode(self):
        a = self._att_with_name("../../etc/passwd")
        self.assertEqual(self.client.get(f"/files/{a.pk}/").status_code, 404)

    @override_settings(USE_X_ACCEL_REDIRECT=True)
    def test_path_traversal_name_is_404_x_accel_mode(self):
        a = self._att_with_name("core/news/../../../etc/passwd")
        resp = self.client.get(f"/files/{a.pk}/")
        self.assertEqual(resp.status_code, 404)
        self.assertNotIn("X-Accel-Redirect", resp)

    @override_settings(USE_X_ACCEL_REDIRECT=True)
    def test_absolute_name_is_404(self):
        a = self._att_with_name("/etc/passwd")
        self.assertEqual(self.client.get(f"/files/{a.pk}/").status_code, 404)

    def test_default_mode_has_no_x_accel_header(self):
        a = Attachment(content_object=self.news(1), kind=AttachmentKind.FILE, title="f")
        a.file.save("x.pdf", ContentFile(b"%PDF-1.4 test"), save=False)
        a.save()
        self.addCleanup(a.file.storage.delete, a.file.name)
        resp = self.client.get(f"/files/{a.pk}/")
        self.assertEqual(resp.status_code, 200)
        self.assertNotIn("X-Accel-Redirect", resp)
