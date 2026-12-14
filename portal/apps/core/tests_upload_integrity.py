"""
سلامت فایل‌های بارگذاری‌شده (ظاهر فایل ≠ محتوای واقعی) و مقاومت پارسر اکسل/CSV در برابر ورودی خراب.

دو کلاس آخر رگرسیون سه باگ قبلی‌اند (فایل بریده‌شده پذیرفته می‌شد؛ CSV خراب ۵۰۰ می‌داد).
"""
import hashlib
import io
import os
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path

import openpyxl
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, override_settings
from django.urls import reverse
from PIL import Image

from apps.certificates import excel
from apps.core.models import Attachment
from apps.core.testing import BaseTestCase, mgmt
from apps.core.utils import upload_to_uuid
from apps.core.validators import AllowedFileType


# ───────────────────────── سازندهٔ فایل‌های واقعی ─────────────────────────
def noise_image(fmt, size=(400, 300)):
    buf = io.BytesIO()
    Image.effect_noise(size, 80).convert("RGB").save(buf, fmt)
    return buf.getvalue()


def real_pdf(extra=4000):
    return b"%PDF-1.4\n" + os.urandom(extra).replace(b"%%EOF", b"") + b"\n%%EOF\n"


def real_xlsx():
    buf = io.BytesIO()
    wb = openpyxl.Workbook()
    wb.active.append(["نام", "کد"])
    wb.active.append(["علی", "1"])
    wb.save(buf)
    return buf.getvalue()


def real_docx():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", "<w:document/>")
    return buf.getvalue()


def check(kind, name, data):
    AllowedFileType(kind)(SimpleUploadedFile(name, data))


class ValidFilesAreAccepted(SimpleTestCase):
    """مثبت‌های واقعی: اگر اینجا شکست بخورد، کاربر فایل سالم خودش را نمی‌تواند بارگذاری کند."""

    def test_real_files_of_every_kind(self):
        cases = [
            ("image", "a.png", noise_image("PNG")), ("image", "a.jpg", noise_image("JPEG")),
            ("image", "a.jpeg", noise_image("JPEG")), ("image", "a.gif", noise_image("GIF")),
            ("image", "a.webp", noise_image("WEBP")),
            ("file", "a.pdf", real_pdf()), ("file", "A.PDF", real_pdf()),  # پسوند بزرگ
            ("file", "a.xlsx", real_xlsx()), ("file", "a.docx", real_docx()), ("file", "a.zip", real_docx()),
            ("file", "a.txt", "سلام\n".encode()), ("file", "a.csv", "a,b\n1,2\n".encode()),
            ("audio", "a.mp3", b"ID3\x03" + os.urandom(64)), ("audio", "a.ogg", b"OggS" + os.urandom(64)),
            ("audio", "a.wav", b"RIFF" + os.urandom(64)),
            ("video", "a.mp4", b"\x00\x00\x00 ftypmp42" + os.urandom(64)),
            ("video", "a.webm", b"\x1a\x45\xdf\xa3" + os.urandom(64)),
        ]
        for kind, name, data in cases:
            with self.subTest(name=name):
                check(kind, name, data)


class SpoofedFilesAreRejected(SimpleTestCase):
    """پسوند مجاز + محتوای دیگر (اجرایی، HTML، اسکریپت) نباید رد شود."""

    def test_content_does_not_match_extension(self):
        html = b"<html><script>alert(1)</script></html>"
        php = b"<?php system($_GET['c']); ?>"
        exe = b"MZ\x90\x00" + os.urandom(64)
        elf = b"\x7fELF" + os.urandom(64)
        cases = [
            ("file", "a.pdf", html), ("file", "a.pdf", exe), ("file", "a.docx", exe), ("file", "a.xlsx", elf),
            ("file", "a.zip", b"%PDF-1.4"), ("file", "a.doc", b"PK\x03\x04"), ("file", "a.txt", b"a\x00b"),
            ("image", "a.png", html), ("image", "a.jpg", php), ("image", "a.gif", exe), ("image", "a.webp", b""),
            ("video", "a.mp4", exe), ("video", "a.webm", b"\x00\x00\x00 ftypmp42"),  # mp4 با پسوند webm
            ("audio", "a.mp3", exe), ("audio", "a.wav", b"OggS"),
        ]
        for kind, name, data in cases:
            with self.subTest(name=name, head=data[:6]):
                with self.assertRaises(ValidationError):
                    check(kind, name, data)

    def test_dangerous_or_odd_extensions(self):
        pdf = real_pdf()
        for name in ("a.exe", "a.php", "a.html", "a.svg", "a.js", "a.sh", "a.pdf.exe", "a.pdf ", "a.pdf.", ".pdf", "pdf", "a.pdf\x00.exe"):
            with self.subTest(name=name):
                with self.assertRaises(ValidationError):
                    check("file", name, pdf)
        check("file", "shell.php.pdf", pdf)  # پسوند آخر ملاک است؛ نام ذخیره‌شده را بعداً uuid می‌کنیم (تست پایین)

    def test_image_pixel_bomb_is_rejected(self):
        """فایل کوچک با ابعاد غول‌آسا (۴۰۰ میلیون پیکسل) باید رد شود، نه اینکه RAM را بخورد."""
        buf = io.BytesIO()
        Image.new("1", (20000, 20000)).save(buf, "PNG")
        self.assertLess(len(buf.getvalue()), 1 << 20)  # واقعاً «کوچک» است
        with self.assertRaises(ValidationError):
            check("image", "bomb.png", buf.getvalue())

    @override_settings(UPLOAD_RULES={"file": {"extensions": ["pdf"], "max_size_mb": 1}})
    def test_size_limit_boundary(self):
        limit = 1024 * 1024
        pdf, eof = b"%PDF-1.4\n", b"\n%%EOF"

        def build(n):  # PDF سالم با طول دقیق n بایت
            return pdf + b"0" * (n - len(pdf) - len(eof)) + eof

        check("file", "ok.pdf", build(limit))                  # دقیقاً سقف: مجاز
        with self.assertRaises(ValidationError) as cm:
            check("file", "big.pdf", build(limit + 1))         # یک بایت بیشتر: رد
        self.assertEqual(cm.exception.code, "too_large")


class StoredNameIsSafe(SimpleTestCase):
    def test_storage_path_never_contains_user_input(self):
        class Meta:
            app_label, model_name = "news", "attachment"

        class Inst:
            _meta = Meta

        for name in ("../../etc/passwd.pdf", "..\\..\\win.pdf", "a/b/c.pdf", "x\x00.pdf", "نام فارسی.pdf",
                     "a" * 400 + ".pdf", "\u202egpj.exe", "evil.pdf;rm -rf.pdf", "a.p\u0064f/../../x"):
            with self.subTest(name=name):
                path = upload_to_uuid(Inst, name)
                self.assertNotIn("..", path)
                self.assertFalse(path.startswith("/"))
                self.assertRegex(path, r"^news/attachment/\d{4}/\d{2}/[0-9a-f]{32}(\.[a-z0-9]{0,9})?$")


# ───────────────────────── مسیر کامل داشبورد (HTTP) ─────────────────────────
def news_post(title, **extra):
    data = {"title": title, "subtitle": "", "slug": "", "summary": "", "body": "<p>متن</p>", "cover_alt": "",
            "priority": "normal", "status": "draft", "visibility": "public", "meta_title": "", "meta_description": "",
            **mgmt("attachments", 1), "attachments-0-kind": "file", "attachments-0-role": "general",
            "attachments-0-order": "0", "attachments-0-is_public": "on"}
    data.update(extra)
    return data


class DashboardRoundTrip(BaseTestCase):
    def setUp(self):
        super().setUp()
        self.tmp = tempfile.mkdtemp(prefix="upl-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        ov = override_settings(MEDIA_ROOT=self.tmp)
        ov.enable()
        self.addCleanup(ov.disable)
        self.login(self.admin)

    def upload(self, name, data, title="خبر فایل"):
        return self.client.post(reverse("dashboard:news_create"),
                                news_post(title, **{"attachments-0-file": SimpleUploadedFile(name, data)}))

    def test_large_upload_crossing_memory_threshold_is_byte_identical(self):
        """۶ مگابایت > FILE_UPLOAD_MAX_MEMORY_SIZE (۵MB) → از مسیر فایل موقت دیسکی می‌گذرد؛ بایت‌ها باید دقیقاً یکی باشند."""
        data = real_pdf(6 * 1024 * 1024)
        r = self.upload("big.pdf", data)
        self.assertEqual(r.status_code, 302, getattr(r, "context", None) and r.context["form"].errors)
        att = Attachment.objects.get()
        self.assertEqual(att.file_size, len(data))
        with att.file.open("rb") as fh:
            self.assertEqual(hashlib.sha256(fh.read()).hexdigest(), hashlib.sha256(data).hexdigest())

    def test_hostile_filename_is_stored_under_uuid_inside_media_root(self):
        r = self.upload("../../evil.pdf", real_pdf())
        self.assertEqual(r.status_code, 302)
        att = Attachment.objects.get()
        stored = Path(att.file.path).resolve()
        self.assertTrue(str(stored).startswith(str(Path(self.tmp).resolve()) + os.sep))
        self.assertNotIn("evil", att.file.name)
        self.assertNotIn("..", att.original_name)

    def test_rejected_upload_leaves_no_file_and_no_row(self):
        for name, data in (("fake.pdf", b"<html>"), ("x.exe", b"MZ"), ("a.png", b"not-an-image")):
            kind = "image" if name.endswith("png") else "file"
            r = self.client.post(reverse("dashboard:news_create"),
                                 news_post(f"رد {name}", **{"attachments-0-kind": kind,
                                                            "attachments-0-file": SimpleUploadedFile(name, data)}))
            self.assertEqual(r.status_code, 400, name)
        self.assertEqual(Attachment.objects.count(), 0)
        self.assertEqual([p for p in Path(self.tmp).rglob("*") if p.is_file()], [])

    def test_empty_file_is_rejected(self):
        r = self.upload("empty.pdf", b"")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(Attachment.objects.count(), 0)

    def test_download_returns_identical_bytes_and_single_line_header(self):
        """نام اصلی فایل در دیتابیس ممکن است هر چیزی باشد (CR/LF، نقل‌قول)؛ هدر دانلود نباید شکسته شود."""
        from django.utils import timezone

        from apps.news.models import News

        data = real_pdf(50_000)
        self.assertEqual(self.upload("ok.pdf", data, "خبر دانلود").status_code, 302)
        News.objects.update(status="published", published_at=timezone.now())
        Attachment.objects.update(original_name='x\r\nSet-Cookie: a=b"; filename*=UTF-8\'\'evil.exe')
        att = Attachment.objects.get()
        self.client.logout()
        r = self.client.get(reverse("core:download", args=[att.pk]))
        self.assertEqual(r.status_code, 200)
        body = b"".join(r.streaming_content)
        self.assertEqual(hashlib.sha256(body).digest(), hashlib.sha256(data).digest())
        disp = r["Content-Disposition"]
        self.assertNotIn("\n", disp)
        self.assertNotIn("\r", disp)
        self.assertNotIn("Set-Cookie", r.headers)
        self.assertEqual(r["X-Content-Type-Options"], "nosniff")


# ───────────────────────── اکسل / CSV خراب ─────────────────────────
class ExcelParserHardening(SimpleTestCase):
    def parse(self, name, data):
        return excel.parse_upload(SimpleUploadedFile(name, data))

    def test_bad_inputs_give_friendly_error_not_crash(self):
        x = real_xlsx()
        zero_wb = io.BytesIO()
        with zipfile.ZipFile(zero_wb, "w") as z:
            z.writestr("hello.txt", "x")
        cases = {
            "garbage xlsx": ("a.xlsx", os.urandom(2000)),
            "truncated xlsx": ("a.xlsx", x[: len(x) // 2]),
            "zip without workbook": ("a.xlsx", zero_wb.getvalue()),
            "csv bytes named xlsx": ("a.xlsx", b"a,b\n1,2\n"),
            "legacy xls": ("a.xls", b"\xd0\xcf\x11\xe0" + os.urandom(100)),
            "wrong extension": ("a.exe", x),
            "empty csv": ("a.csv", b""),
            "bom only csv": ("a.csv", b"\xef\xbb\xbf"),
            "header only csv": ("a.csv", "نام,کد\n".encode()),
            "over 5MB": ("a.csv", b"a,b\n" + b"1,2\n" * 1_400_000),
        }
        for label, (name, data) in cases.items():
            with self.subTest(label):
                with self.assertRaises(excel.ExcelError):
                    self.parse(name, data)

    def test_xlsx_zip_bomb_is_refused(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("xl/workbook.xml", "<workbook/>")
            z.writestr("xl/worksheets/sheet1.xml", b"0" * (70 * 1024 * 1024))  # ~۷۰MB باز‌شده، چند KB فشرده
        self.assertLess(len(buf.getvalue()), 200 * 1024)
        with self.assertRaises(excel.ExcelError):
            self.parse("bomb.xlsx", buf.getvalue())

    def test_sparse_sheets_do_not_burn_cpu(self):
        """سلولی در ردیف ۱٬۰۴۸٬۵۷۶ و ۴۰ برگه؛ پردازش باید در حد چند ثانیه تمام شود."""
        import time

        wb = openpyxl.Workbook()
        for i in range(40):
            ws = wb.create_sheet(f"s{i}")
            ws.append(["h"])
            ws["A1048576"] = "z"
        buf = io.BytesIO()
        wb.save(buf)
        t = time.monotonic()
        self.parse("sparse.xlsx", buf.getvalue())
        self.assertLess(time.monotonic() - t, 10)

    def test_good_files_still_parse(self):
        cols, rows, _ = self.parse("a.xlsx", real_xlsx())
        self.assertEqual((cols, rows), (["نام", "کد"], [["علی", "1"]]))
        cols, rows, _ = self.parse("a.csv", "نام;کد\nعلی;1\n".encode())
        self.assertEqual((cols, rows), (["نام", "کد"], [["علی", "1"]]))


# ───────────────────────── رفتارهای ناقص فعلی (باید اصلاح شوند) ─────────────────────────
class TruncatedFilesAreRejected(SimpleTestCase):
    """
    فایل نیمه‌بارگذاری‌شده/بریده‌شده (قطع اینترنت، دیسک پر) قبلاً پذیرفته می‌شد چون فقط ابتدای فایل سنجیده می‌شد.
    تصویر باید کامل رمزگشایی شود (verify() برای JPEG/GIF بریده کافی نیست).
    """

    def test_truncated_jpeg_and_gif_rejected(self):
        for fmt, name in (("JPEG", "a.jpg"), ("GIF", "a.gif")):
            data = noise_image(fmt)
            with self.subTest(fmt), self.assertRaises(ValidationError):
                check("image", name, data[: int(len(data) * 0.6)])

    def test_truncated_pdf_rejected(self):
        with self.assertRaises(ValidationError):
            check("file", "a.pdf", real_pdf()[:3000])  # بدون %%EOF

    def test_truncated_office_zip_rejected(self):
        x = real_xlsx()
        for name, data in (("a.xlsx", x[: len(x) // 2]), ("a.docx", b"PK"), ("a.zip", real_docx()[:50])):
            with self.subTest(name), self.assertRaises(ValidationError):
                check("file", name, data)  # باید با zipfile.is_zipfile / testzip سنجید


class CsvNeverCrashes(SimpleTestCase):
    """csv.Error باید به پیام فارسی (ExcelError) تبدیل شود، نه صفحهٔ ۵۰۰."""

    def test_oversized_cell_gives_excel_error(self):
        with self.assertRaises(excel.ExcelError):
            excel.parse_upload(SimpleUploadedFile("a.csv", b"name,code\n" + b"x" * 200_000 + b",1\n"))

    def test_xlsx_content_named_csv_gives_excel_error(self):
        with self.assertRaises(excel.ExcelError):
            excel.parse_upload(SimpleUploadedFile("a.csv", real_xlsx()))
