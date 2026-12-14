"""
آپلود همزمان: چند کاربر/درخواست با هم فایل می‌فرستند؛ هیچ بایتی نباید گم یا قاطی شود، شمارنده‌ها دقیق بمانند،
و درخواستِ بازنده در رقابت به خطای ۵۰۰ یا فایل یتیم روی دیسک نرسد.

اجرا:  python manage.py test apps.core.tests_upload_concurrency --settings=config.settings.test
(نخ‌ها با Barrier همزمان رها می‌شوند. روی SQLite نوشتن‌ها صف می‌کشند؛ روی Postgres رقابت واقعی‌تر است — همین تست‌ها را
با DATABASE_URL پستگرس هم اجرا کنید.)
"""
import hashlib
import io
import os
import shutil
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connections
from django.test import Client, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from apps.accounts.models import Role, User
from apps.core.models import Attachment
from apps.core.testing import PW, mgmt
from apps.news.models import News

N = 8


def run_parallel(fn, args_list, timeout=120):
    """fn(arg) را برای همهٔ آرگومان‌ها هم‌زمان (با Barrier) در نخ‌های جدا اجرا می‌کند؛ نتیجه‌ها به ترتیب."""
    barrier = threading.Barrier(len(args_list))

    def worker(arg):
        try:
            barrier.wait(timeout=30)
            return fn(arg)
        finally:
            connections.close_all()  # هر نخ اتصال خودش را ببندد، وگرنه حذف دیتابیس تست قفل می‌شود

    with ThreadPoolExecutor(max_workers=len(args_list)) as ex:
        futures = [ex.submit(worker, a) for a in args_list]
        return [f.result(timeout=timeout) for f in futures]


def pdf_payload(i, size=300_000):
    return b"%PDF-1.4\n" + f"doc-{i}\n".encode() + os.urandom(size).replace(b"%%EOF", b"") + b"\n%%EOF\n"


def sha(b):
    return hashlib.sha256(b).hexdigest()


def news_post(title, **extra):
    data = {"title": title, "subtitle": "", "slug": "", "summary": "", "body": "<p>متن</p>", "cover_alt": "",
            "priority": "normal", "status": "draft", "visibility": "public", "meta_title": "", "meta_description": "",
            **mgmt("attachments", 1), "attachments-0-kind": "file", "attachments-0-role": "general",
            "attachments-0-order": "0", "attachments-0-is_public": "on"}
    data.update(extra)
    return data


class ConcurrentBase(TransactionTestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="conc-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        ov = override_settings(MEDIA_ROOT=self.tmp)
        ov.enable()
        self.addCleanup(ov.disable)
        self.admins = [User.objects.create_user(f"admin{i}", password=PW, role=Role.ADMIN) for i in range(N)]

    def client_for(self, user):
        c = Client()
        c.force_login(user)
        return c

    def media_files(self):
        return sorted(p for p in Path(self.tmp).rglob("*") if p.is_file())


class ParallelDashboardUploads(ConcurrentBase):
    def test_parallel_attachment_uploads_are_byte_exact_and_isolated(self):
        """N نویسنده هم‌زمان خبر + پیوست (همه با نام فایل یکسان «report.pdf») می‌سازند."""
        payloads = {i: pdf_payload(i) for i in range(N)}

        def go(i):
            c = self.client_for(self.admins[i])
            return c.post(reverse("dashboard:news_create"),
                          news_post(f"خبر همزمان {i}", **{"attachments-0-file": SimpleUploadedFile("report.pdf", payloads[i])})).status_code

        self.assertEqual(run_parallel(go, range(N)), [302] * N)

        atts = list(Attachment.objects.select_related())
        self.assertEqual(len(atts), N)
        self.assertEqual(len({a.file.name for a in atts}), N, "دو پیوست روی یک نام ذخیره‌سازی افتادند")
        self.assertEqual(len(self.media_files()), N, "تعداد فایل روی دیسک با تعداد رکوردها نمی‌خواند")
        by_hash = {sha(p): i for i, p in payloads.items()}
        for a in atts:
            with a.file.open("rb") as fh:
                body = fh.read()
            self.assertIn(sha(body), by_hash, "محتوای فایل ذخیره‌شده با هیچ‌کدام از ارسال‌ها نمی‌خواند (قاطی/خراب)")
            self.assertEqual(a.file_size, len(body))
            # فایل هر خبر باید همان فایلی باشد که صاحبش فرستاده
            self.assertEqual(a.content_object.title, f"خبر همزمان {by_hash[sha(body)]}")

    def test_parallel_editor_image_uploads(self):
        """آپلود هم‌زمان تصویر در ویرایشگر متن: هر پاسخ URL یکتا و محتوا برابر ارسال."""
        imgs = {}
        for i in range(N):
            buf = io.BytesIO()
            Image.new("RGB", (64 + i, 64 + 2 * i), (i * 30 % 255, 10, 200)).save(buf, "PNG")
            imgs[i] = buf.getvalue()

        def go(i):
            r = self.client_for(self.admins[i]).post(
                reverse("dashboard:editor_upload"), {"image": SimpleUploadedFile("pic.png", imgs[i], "image/png")})
            return r.status_code, r.json().get("url")

        res = run_parallel(go, range(N))
        self.assertEqual([s for s, _ in res], [200] * N)
        self.assertEqual(len({u for _, u in res}), N, "URL تکراری برگردانده شد")
        on_disk = {sha(p.read_bytes()) for p in self.media_files()}
        self.assertEqual(on_disk, {sha(b) for b in imgs.values()})

    def test_parallel_downloads_count_exactly(self):
        """۴۰ دانلود هم‌زمان → download_count دقیقاً ۴۰ و همهٔ پاسخ‌ها کامل و درست."""
        news = News.objects.create(title="عمومی", slug="pub-1", status="published", published_at=timezone.now())
        data = pdf_payload(0, 200_000)
        att = Attachment(content_object=news, kind="file", file=SimpleUploadedFile("a.pdf", data))
        att.full_clean() if False else att.save()
        url = reverse("core:download", args=[att.pk])
        total = 40

        def go(_):
            r = Client().get(url)
            return r.status_code, sha(b"".join(r.streaming_content))

        res = run_parallel(go, range(total))
        self.assertEqual(set(res), {(200, sha(data))})
        att.refresh_from_db()
        self.assertEqual(att.download_count, total)


class RaceOnSameObject(ConcurrentBase):
    """رقابت واقعی: دو نفر همزمان روی «یک» شیء چیزی می‌گذارند که با هم نمی‌خواند (یک «فایل اصلی» یکتا)."""

    def test_two_editors_set_primary_attachment_at_once(self):
        news = News.objects.create(title="مشترک", slug="shared-1", status="draft")
        payloads = {i: pdf_payload(i, 100_000) for i in range(2)}

        def go(i):
            c = self.client_for(self.admins[i])
            data = news_post("مشترک", slug="shared-1", **mgmt("attachments", 1, 0),
                             **{"attachments-0-is_primary": "on",
                                "attachments-0-file": SimpleUploadedFile(f"p{i}.pdf", payloads[i])})
            return c.post(reverse("dashboard:news_edit", args=[news.pk]), data).status_code

        codes = run_parallel(go, range(2))
        self.assertTrue(all(c in (302, 400) for c in codes), f"پاسخ غیرمنتظره (احتمالاً ۵۰۰): {codes}")
        self.assertEqual(Attachment.objects.filter(is_primary=True).count(), 1, "باید دقیقاً یک فایل اصلی بماند")
        self.assertEqual(sorted(codes), [302, 400], "یکی باید برنده و دیگری با پیام خطای فرم رد شود")

    def test_losing_request_leaves_no_orphan_file(self):
        """
        FileField پیش از INSERT فایل را روی دیسک می‌نویسد؛ وقتی تراکنشِ بازنده برگردد (rollback)،
        save_with_formsets باید فایل او را پاک کند تا بی‌صاحب نماند.
        """
        news = News.objects.create(title="مشترک۲", slug="shared-2", status="draft")

        def go(i):
            data = news_post("مشترک۲", slug="shared-2", **mgmt("attachments", 1, 0),
                             **{"attachments-0-is_primary": "on",
                                "attachments-0-file": SimpleUploadedFile(f"p{i}.pdf", pdf_payload(i, 50_000))})
            return self.client_for(self.admins[i]).post(reverse("dashboard:news_edit", args=[news.pk]), data).status_code

        run_parallel(go, range(2))
        self.assertEqual(len(self.media_files()), Attachment.objects.count())

    def test_same_title_created_in_parallel_never_500s_or_orphans_rows(self):
        """همهٔ نویسنده‌ها یک عنوان را همزمان می‌سازند (رقابت روی اسلاگ خودکار)؛ پاسخ‌ها فقط ۳۰۲ یا ۴۰۰ و اسلاگ‌ها یکتا."""
        def go(i):
            return self.client_for(self.admins[i]).post(reverse("dashboard:news_create"), news_post("عنوان یکسان")).status_code

        codes = run_parallel(go, range(N))
        self.assertTrue(all(c in (302, 400) for c in codes), codes)
        slugs = list(News.objects.values_list("slug", flat=True))
        self.assertEqual(len(slugs), len(set(slugs)))
        self.assertEqual(len(slugs), codes.count(302), "تعداد خبرهای ساخته‌شده با تعداد پاسخ‌های موفق نمی‌خواند")
