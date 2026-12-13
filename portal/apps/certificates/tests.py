import io
import json
import os
import shutil
import tempfile
import time
import zipfile

import openpyxl
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from PIL import Image, ImageDraw

from apps.accounts.models import Role, User
from apps.core.testing import PW

from . import design, excel, rendering, services
from . import permissions as cperms
from .fonts import default_family, family_names
from .models import Certificate, CertProject, CertTemplate, SerialCounter, Signer, Stamp
from .pdfwriter import PdfBuilder

TMP = tempfile.mkdtemp(prefix="certtest-")
MEDIA = tempfile.mkdtemp(prefix="certmedia-")


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)
    shutil.rmtree(MEDIA, ignore_errors=True)


def png_bytes(size=(1200, 850), color="#fbf8ef", mode="RGB"):
    im = Image.new(mode, size, color)
    ImageDraw.Draw(im).rectangle([20, 20, size[0] - 20, size[1] - 20], outline="#b08d3c", width=6)
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


def xlsx_file(rows, name="people.xlsx"):
    wb = openpyxl.Workbook()
    ws = wb.active
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return SimpleUploadedFile(name, buf.getvalue(), content_type="application/vnd.ms-excel")


PEOPLE = [
    ["نام", "نام خانوادگی", "کد پرسنلی", "کد ملی"],
    ["علی", "رضایی", 1001, "0499370899"],
    ["مریم", "احمدی", 1002, "0067749828"],
    ["", "ناقص", 1003, ""],
]


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user("admin1", password=PW, role=Role.ADMIN)
        cls.viewer = User.objects.create_user("viewer1", password=PW)
        cls.author = User.objects.create_user("author1", password=PW, role=Role.STAFF, module_perms=["news"])
        cls.author2 = User.objects.create_user("author2", password=PW, role=Role.STAFF, module_perms=["news"])

    def setUp(self):
        cache.clear()
        services.clear_memory_caches()
        self._ov = override_settings(CERT_TEMP_ROOT=TMP, MEDIA_ROOT=MEDIA)
        self._ov.enable()
        self.addCleanup(self._ov.disable)

    def make_signer(self, name="دکتر محمدی", user=None):
        sig = Image.new("RGBA", (300, 120), (0, 0, 0, 0))
        ImageDraw.Draw(sig).line([(10, 100), (100, 20), (200, 100), (290, 30)], fill=(10, 30, 160, 255), width=6)
        buf = io.BytesIO()
        sig.save(buf, "PNG")
        s = Signer(name=name, title="مدیرکل", created_by=user)
        s.signature.save("s.png", io.BytesIO(buf.getvalue()) and __import__("django.core.files.base", fromlist=["ContentFile"]).ContentFile(buf.getvalue()), save=False)
        s.save()
        return s

    def make_stamp(self, name="مهر اداره", user=None, active=True):
        from django.core.files.base import ContentFile

        im = Image.new("RGBA", (200, 200), (0, 0, 0, 0))
        ImageDraw.Draw(im).ellipse([10, 10, 190, 190], outline=(180, 20, 20, 255), width=14)
        buf = io.BytesIO()
        im.save(buf, "PNG")
        m = Stamp(name=name, created_by=user, is_active=active)
        m.image.save("m.png", ContentFile(buf.getvalue()), save=False)
        m.save()
        return m

    def make_template(self, user=None, with_design=True, signer=None, stamp=None):
        from django.core.files.base import ContentFile

        t = CertTemplate(title="تقدیرنامه", created_by=user or self.admin, width_px=1200, height_px=850)
        t.background.save("bg.png", ContentFile(png_bytes()), save=False)
        if with_design:
            els = [
                {"id": "t1", "type": "text", "x": .5, "y": .3, "w": .6, "h": .1, "size": .06, "bold": True,
                 "paras": [{"a": "center", "r": [{"t": "{نام} {نام خانوادگی}"}]}]},
                {"id": "t2", "type": "text", "x": .5, "y": .55, "w": .7, "h": .25, "size": .035, "multiline": True, "align": "justify",
                 "paras": [{"a": "", "r": [{"t": "بدین‌وسیله از "}, {"t": "{نام}", "b": 1, "u": 1}, {"t": " با کد {کد پرسنلی} در «{عنوان گواهی}» تقدیر می‌شود."}]}]},
                {"id": "t3", "type": "text", "x": .2, "y": .9, "w": .3, "h": .05, "size": .03, "paras": [{"r": [{"t": "شماره: {شماره گواهی}"}]}]},
                {"id": "q1", "type": "qr", "x": .85, "y": .85, "w": .12, "h": .17},
            ]
            if signer:
                els.append({"id": "s1", "type": "signature", "x": .5, "y": .8, "w": .2, "h": .15, "signer": signer.pk, "caption": True})
            if stamp:
                els.append({"id": "m1", "type": "stamp", "x": .3, "y": .8, "w": .15, "h": .2, "stamp": stamp.pk})
            t.design, err = design.clean_design(els, family_names(), default_family(), None)
            assert err is None, err
        t.save()
        return t

    def allow(self, user):
        """مدیر در فرم کاربر تیک «گواهی و تقدیرنامه» را برای این همکار می‌زند."""
        user.module_perms = [*user.module_perms, "certificates"]
        user.save(update_fields=["module_perms"])


# ───────────────────────── واحدهای خالص ─────────────────────────
class DesignTests(TestCase):
    def test_clean_rejects_bad_type_and_clamps(self):
        els, err = design.clean_design([{"type": "evil"}], ["Vazirmatn"], "Vazirmatn")
        self.assertTrue(err)
        els, err = design.clean_design([{"type": "text", "x": 5, "y": -1, "w": 9, "h": 0, "size": 9, "color": "red",
                                         "font": "Nope", "paras": [{"r": [{"t": "x"}]}]}], ["Vazirmatn"], "Vazirmatn")
        self.assertIsNone(err)
        e = els[0]
        self.assertEqual((e["x"], e["y"], e["w"]), (1, 0, 1))
        self.assertEqual(e["color"], "#000000")
        self.assertEqual(e["font"], "Vazirmatn")
        self.assertLessEqual(e["size"], 0.30)

    def test_too_many_elements(self):
        _, err = design.clean_design([{"type": "qr"}] * 41, [], "")
        self.assertTrue(err)

    def test_rich_runs_merge_and_clean(self):
        paras, err = design.clean_paras([{"a": "bogus", "r": [{"t": "a", "b": 1}, {"t": "b", "b": 1}, {"t": "c", "c": "#12"}]}], ["Amiri"])
        self.assertIsNone(err)
        self.assertEqual(paras[0]["a"], "")
        self.assertEqual(paras[0]["r"], [{"t": "ab", "b": 1}, {"t": "c"}])

    def test_rich_italic_strike_direction_kept_and_cleaned(self):
        paras, err = design.clean_paras([
            {"a": "left", "d": "ltr", "r": [{"t": "a", "i": 1}, {"t": "b", "i": 1, "k": 1}, {"t": "c", "i": 0}]},
            {"d": "sideways", "r": [{"t": "x"}]},
            {"d": "rtl", "r": [{"t": "y"}]},
        ], [])
        self.assertIsNone(err)
        self.assertEqual(paras[0]["d"], "ltr")
        self.assertEqual(paras[0]["r"], [{"t": "a", "i": 1}, {"t": "b", "i": 1, "k": 1}, {"t": "c"}])
        self.assertNotIn("d", paras[1])             # جهت نامعتبر حذف می‌شود
        self.assertEqual(paras[2]["d"], "rtl")

    def test_unknown_signer_rejected(self):
        _, err = design.clean_design([{"type": "signature", "signer": 99}], [], "", allowed_signer_ids={1})
        self.assertTrue(err)

    def test_variables(self):
        els, _ = design.clean_design([{"type": "text", "paras": [{"r": [{"t": "{نام} و {شماره گواهی} و {نام}"}]}]}], [], "")
        self.assertEqual(design.external_variables(els), ["نام"])

    def test_norm_name_arabic_and_zwnj(self):
        self.assertEqual(design.norm_name("نام\u200cخانوادگی"), design.norm_name("نام خانوادگی"))
        self.assertEqual(design.norm_name("كد ملي"), design.norm_name("کد ملی"))


class ExcelTests(TestCase):
    def parse(self, rows, name="a.xlsx"):
        f = xlsx_file(rows, name)
        f.size = len(f.read())
        f.seek(0)
        return excel.parse_upload(f)

    def test_basic_and_numbers(self):
        cols, rows, sheet = self.parse(PEOPLE)
        self.assertEqual(cols, ["نام", "نام خانوادگی", "کد پرسنلی", "کد ملی"])
        self.assertEqual(rows[0][2], "1001")

    def test_empty_rows_skipped_and_duplicate_headers(self):
        cols, rows, _ = self.parse([["نام", "نام"], ["a", "b"], [None, None]])
        self.assertEqual(cols, ["نام", "نام (2)"])
        self.assertEqual(len(rows), 1)

    def test_rejects_non_excel(self):
        f = SimpleUploadedFile("x.xlsx", b"not a zip")
        with self.assertRaises(excel.ExcelError):
            excel.parse_upload(f)
        f = SimpleUploadedFile("x.exe", b"MZ")
        with self.assertRaises(excel.ExcelError):
            excel.parse_upload(f)
        f = SimpleUploadedFile("x.xls", b"\xd0\xcf")
        with self.assertRaises(excel.ExcelError) as ctx:
            excel.parse_upload(f)
        self.assertIn("xlsx", str(ctx.exception))

    def test_csv_and_max_rows(self):
        f = SimpleUploadedFile("p.csv", "نام;کد\nعلی;1\nمریم;2\n".encode("utf-8-sig"))
        cols, rows, _ = excel.parse_upload(f)
        self.assertEqual(cols, ["نام", "کد"])
        self.assertEqual(len(rows), 2)
        f = SimpleUploadedFile("p.csv", "a\n1\n2\n3\n".encode())
        with self.assertRaises(excel.ExcelError):
            excel.parse_upload(f, max_rows=2)

    def test_national_code(self):
        self.assertTrue(excel.valid_national_code("0499370899"))
        self.assertFalse(excel.valid_national_code("1111111111"))
        self.assertEqual(excel.fix_national_code("499370899"), "0499370899")

    def test_suggest_mapping(self):
        m = excel.suggest_mapping(["نام خانوادگی", "کد پرسنلی", "کلاس"], ["نام\u200cخانوادگی", "کد پرسنلی"])
        self.assertEqual(m["نام خانوادگی"], ("نام\u200cخانوادگی", "exact"))
        self.assertEqual(m["کلاس"][0], None)


class RenderTests(TestCase):
    def render(self, els, values=None, size=(1200, 850)):
        elements, err = design.clean_design(els, family_names(), default_family(), None)
        self.assertIsNone(err)
        bg = Image.new("RGB", size, "white")
        from .fonts import make_resolver

        return rendering.render_certificate(bg, elements, values or {}, make_resolver(), {}, "https://x.ir/v/")

    def test_text_draws_pixels_and_variables(self):
        blank = self.render([])
        img = self.render([{"type": "text", "x": .5, "y": .5, "w": .6, "h": .1, "size": .06, "paras": [{"r": [{"t": "{نام}"}]}]}], {"نام": "علی"})
        self.assertNotEqual(blank.tobytes(), img.tobytes())

    def test_missing_variable_renders_blank(self):
        blank = self.render([])
        img = self.render([{"type": "text", "x": .5, "y": .5, "w": .6, "h": .1, "size": .06, "paras": [{"r": [{"t": "{نامعلوم}"}]}]}])
        self.assertEqual(blank.tobytes(), img.tobytes())

    def test_qr_present(self):
        blank = self.render([])
        img = self.render([{"type": "qr", "x": .5, "y": .5, "w": .2, "h": .28}])
        self.assertNotEqual(blank.tobytes(), img.tobytes())

    def test_long_text_shrinks_inside_box(self):
        els = [{"type": "text", "x": .5, "y": .5, "w": .3, "h": .06, "size": .08, "paras": [{"r": [{"t": "محمدرضا حسین‌زاده‌پور عزیزی"}]}]}]
        img = self.render(els)
        # بیرون از کادر (۳۵٪ چپ تصویر) هیچ پیکسل غیرسفیدی نباید باشد
        left = img.crop((0, 0, int(img.width * 0.34), img.height))
        self.assertIsNone(Image.eval(left.convert("L"), lambda p: 255 - p).getbbox())

    def _text(self, paras, **kw):
        el = {"type": "text", "x": .5, "y": .5, "w": .8, "h": .3, "size": .06, "multiline": True, "align": "left"}
        el.update(kw)
        el["paras"] = paras
        return self.render([el], size=(1400, 500))

    def test_italic_and_strike_change_pixels(self):
        plain = self._text([{"r": [{"t": "سلام دنیا Hello"}]}])
        italic = self._text([{"r": [{"t": "سلام دنیا Hello", "i": 1}]}])
        strike = self._text([{"r": [{"t": "سلام دنیا Hello", "k": 1}]}])
        self.assertNotEqual(plain.tobytes(), italic.tobytes())
        self.assertNotEqual(plain.tobytes(), strike.tobytes())
        self.assertNotEqual(italic.tobytes(), strike.tobytes())

    def test_ltr_paragraph_matches_rtl_for_persian_only_line(self):
        # یک خط کاملاً فارسی با چپ‌چین: جهت بند نباید ترتیب کلمه‌ها را عوض کند
        runs = [{"t": "سلام دنیای زیبا ۱۲۳ و متن "}, {"t": "کج", "i": 1}]
        rtl = self._text([{"a": "left", "d": "rtl", "r": runs}])
        ltr = self._text([{"a": "left", "d": "ltr", "r": runs}])
        self.assertEqual(rtl.tobytes(), ltr.tobytes())

    def test_ltr_paragraph_orders_latin_left_to_right_and_aligns_start(self):
        runs = [{"t": "Hello World"}]
        rtl = self._text([{"d": "rtl", "r": runs}], align="right")
        ltr = self._text([{"d": "ltr", "r": runs}], align="left")
        # بند انگلیسی LTR با چپ‌چین = آینهٔ بند RTL با راست‌چین
        self.assertNotEqual(ltr.tobytes(), self.render([], size=(1400, 500)).tobytes())
        bb_r = Image.eval(rtl.convert("L"), lambda p: 255 - p).getbbox()
        bb_l = Image.eval(ltr.convert("L"), lambda p: 255 - p).getbbox()
        self.assertGreater(bb_r[0], 700)      # راست‌چین: متن در نیمهٔ راست
        self.assertLess(bb_l[2], 700)         # چپ‌چین LTR: متن در نیمهٔ چپ

    def test_value_sanitised(self):
        self.assertEqual(rendering.clean_value("a\u202eb\x00c"), "ab c")
        self.assertEqual(len(rendering.clean_value("x" * 1000)), rendering.MAX_VALUE_LEN)

    def test_pdf_writer_valid(self):
        buf = io.BytesIO()
        jpg = io.BytesIO()
        Image.new("RGB", (100, 70), "red").save(jpg, "JPEG")
        pdf = PdfBuilder(buf)
        for _ in range(3):
            pdf.add_jpeg_page(jpg.getvalue(), 100, 70)
        pdf.finish()
        data = buf.getvalue()
        self.assertTrue(data.startswith(b"%PDF-1.4"))
        self.assertIn(b"/Count 3", data)
        self.assertTrue(data.rstrip().endswith(b"%%EOF"))
        # جدول xref باید به اشیاء درست اشاره کند
        start = int(data.rsplit(b"startxref\n", 1)[1].split()[0])
        self.assertTrue(data[start:].startswith(b"xref"))


class TokenTests(TestCase):
    def test_roundtrip_and_tamper(self):
        t = services.make_token("علی رضایی", "دوره", "1405/09/18", "KH-0001")
        self.assertEqual(services.parse_token(t)["name"], "علی رضایی")
        payload, sig = t.split(".")
        self.assertIsNone(services.parse_token(payload + "." + sig[:-2] + "AA"))
        other = services.make_token("کس دیگر", "دوره", "1405/09/18", "KH-0001").split(".")[0]
        self.assertIsNone(services.parse_token(other + "." + sig))
        self.assertIsNone(services.parse_token("garbage"))
        self.assertIsNone(services.parse_token(""))

    def test_key_change_invalidates(self):
        t = services.make_token("a", "b", "c", "d")
        with override_settings(CERT_SIGNING_KEY="another-key"):
            self.assertIsNone(services.parse_token(t))


# ───────────────────────── مالکیت: هر همکار فقط مال خودش؛ مدیر همه ─────────────────────────
class OwnershipTests(Base):
    def setUp(self):
        super().setUp()
        self.allow(self.author)
        self.allow(self.author2)
        self.t1 = self.make_template(user=self.author)
        self.t2 = self.make_template(user=self.author2)
        self.s1 = self.make_signer("امضای یک", user=self.author)
        self.s2 = self.make_signer("امضای دو", user=self.author2)

    def test_template_list_shows_only_own(self):
        self.client.force_login(self.author)
        ids = {t.pk for t in self.client.get(reverse("certs:templates")).context["templates"]}
        self.assertEqual(ids, {self.t1.pk})

    def test_admin_sees_every_template_and_signer(self):
        self.client.force_login(self.admin)
        ids = {t.pk for t in self.client.get(reverse("certs:templates")).context["templates"]}
        self.assertEqual(ids, {self.t1.pk, self.t2.pk})
        names = {s.pk for s in self.client.get(reverse("certs:signers")).context["signers"]}
        self.assertEqual(names, {self.s1.pk, self.s2.pk})

    def test_other_staff_template_is_404_everywhere(self):
        self.client.force_login(self.author)
        self.assertEqual(self.client.get(reverse("certs:template_design", args=[self.t2.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("certs:template_save", args=[self.t2.pk]),
                                          data="{}", content_type="application/json").status_code, 404)
        self.assertEqual(self.client.post(reverse("certs:template_duplicate", args=[self.t2.pk])).status_code, 404)

    def test_signer_list_only_own_and_foreign_is_404(self):
        self.client.force_login(self.author)
        shown = {s.pk for s in self.client.get(reverse("certs:signers")).context["signers"]}
        self.assertEqual(shown, {self.s1.pk})
        self.assertEqual(self.client.get(reverse("certs:signer_edit", args=[self.s2.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("certs:signer_delete", args=[self.s2.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("certs:signer_delete", args=[self.s2.pk])).status_code, 404)
        self.assertTrue(Signer.objects.filter(pk=self.s2.pk).exists())

    def test_staff_can_edit_and_delete_own_signer(self):
        self.client.force_login(self.author)
        self.assertEqual(self.client.get(reverse("certs:signer_edit", args=[self.s1.pk])).status_code, 200)
        self.assertEqual(self.client.post(reverse("certs:signer_delete", args=[self.s1.pk])).status_code, 302)
        self.assertFalse(Signer.objects.filter(pk=self.s1.pk).exists())

    def test_admin_can_edit_staff_signer(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("certs:signer_edit", args=[self.s1.pk])).status_code, 200)

    def test_designer_offers_only_own_signers(self):
        self.client.force_login(self.author)
        initial = self.client.get(reverse("certs:template_design", args=[self.t1.pk])).context["initial"]
        self.assertEqual({s["id"] for s in initial["signers"]}, {self.s1.pk})

    def test_cannot_use_foreign_signer_in_own_template(self):
        self.client.force_login(self.author)
        els = [{"id": "s1", "type": "signature", "x": .5, "y": .8, "w": .2, "h": .15, "signer": self.s2.pk}]
        r = self.client.post(reverse("certs:template_save", args=[self.t1.pk]),
                             data=json.dumps({"elements": els}), content_type="application/json")
        self.assertEqual(r.status_code, 400)

    def test_new_template_and_signer_are_owned_by_creator(self):
        self.client.force_login(self.author)
        self.assertEqual(Signer.objects.get(pk=self.s1.pk).created_by_id, self.author.pk)

    def test_project_private_to_owner_but_admin_sees_all(self):
        job = services.Job.create(self.author, self.t1, "پروژهٔ محرمانهٔ یک", ["نام", "کد ملی"], [["علی", "0499370899"]])
        self.assertIsNotNone(services.Job.load(job.pk, self.author))
        self.assertIsNone(services.Job.load(job.pk, self.author2))
        self.assertIsNotNone(services.Job.load(job.pk, self.admin))
        self.client.force_login(self.author2)
        self.assertEqual(self.client.get(reverse("certs:project", args=[job.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("certs:project_activate", args=[job.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("certs:project_preview", args=[job.pk, 1])).status_code, 404)
        r = self.client.get(reverse("certs:home"))
        self.assertNotContains(r, "محرمانهٔ یک")  # فهرست دیگران را نمی‌بیند
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("certs:project", args=[job.pk]), follow=True).status_code, 200)  # پروژهٔ در حال راه‌اندازی به مرحلهٔ جاری می‌رود
        self.assertContains(self.client.get(reverse("certs:home")), job.title)


# ───────────────────────── دسترسی ─────────────────────────
class AccessTests(Base):
    def test_anonymous_redirected_viewer_and_unlisted_author_denied(self):
        self.assertEqual(self.client.get(reverse("certs:home")).status_code, 302)
        self.client.force_login(self.viewer)
        self.assertEqual(self.client.get(reverse("certs:home")).status_code, 403)
        self.client.force_login(self.author)
        self.assertEqual(self.client.get(reverse("certs:home")).status_code, 403)

    def test_ticked_staff_gets_in_and_manages_own_signers(self):
        self.allow(self.author)
        self.client.force_login(self.author)
        self.assertEqual(self.client.get(reverse("certs:home")).status_code, 200)
        self.assertEqual(self.client.get(reverse("certs:templates")).status_code, 200)
        self.assertEqual(self.client.get(reverse("certs:signers")).status_code, 200)

    def test_operators_page_is_gone(self):
        from django.urls import NoReverseMatch

        with self.assertRaises(NoReverseMatch):
            reverse("certs:operators")

    def test_untick_removes_access(self):
        self.allow(self.author)
        self.author.module_perms = ["news"]
        self.author.save(update_fields=["module_perms"])
        self.client.force_login(self.author)
        self.assertEqual(self.client.get(reverse("certs:home")).status_code, 403)

    def test_inactive_user_denied(self):
        self.allow(self.author)
        self.author.is_active = False
        self.author.save(update_fields=["is_active"])
        self.assertFalse(self.client.login(username="author1", password=PW))

    def test_certificates_tick_appears_in_user_form_and_is_saved(self):
        self.client.force_login(self.admin)
        html = self.client.get(reverse("dashboard:users_create")).content.decode()
        self.assertIn('value="certificates"', html)
        self.assertIn("گواهی و تقدیرنامه", html)
        r = self.client.post(reverse("dashboard:users_create"), {
            "username": "certuser", "first_name": "گ", "last_name": "ک", "role": "staff",
            "module_perms": ["certificates"], "is_active": "on", "password1": "Zx9-strong-pass-77", "password2": "Zx9-strong-pass-77",
        })
        self.assertEqual(r.status_code, 302)
        u = User.objects.get(username="certuser")
        self.assertEqual(u.module_perms, ["certificates"])
        self.client.force_login(u)
        self.assertEqual(self.client.get(reverse("certs:home")).status_code, 200)

    def test_nav_link_only_for_allowed(self):
        self.client.force_login(self.author)
        self.assertNotContains(self.client.get(reverse("dashboard:home")), reverse("certs:home"))
        self.allow(self.author)
        self.assertContains(self.client.get(reverse("dashboard:home")), reverse("certs:home"))

    def test_template_edit_only_owner_or_admin(self):
        self.allow(self.author)
        self.allow(self.author2)
        t = self.make_template(user=self.author)
        self.client.force_login(self.author2)
        self.assertEqual(self.client.get(reverse("certs:template_edit", args=[t.pk])).status_code, 404)
        r = self.client.post(reverse("certs:template_save", args=[t.pk]), json.dumps({"elements": []}), content_type="application/json")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(self.client.get(reverse("certs:template_design", args=[t.pk])).status_code, 404)  # مال دیگری دیده نمی‌شود
        self.client.force_login(self.author)
        self.assertEqual(self.client.get(reverse("certs:template_edit", args=[t.pk])).status_code, 200)
        self.client.force_login(self.admin)  # مدیر همه را می‌بیند و ویرایش می‌کند
        self.assertEqual(self.client.get(reverse("certs:template_edit", args=[t.pk])).status_code, 200)


# ───────────────────────── جریان کامل ─────────────────────────
class FlowTests(Base):
    def setUp(self):
        super().setUp()
        self.allow(self.author)
        self.signer = self.make_signer()
        self.tpl = self.make_template(user=self.author, signer=self.signer)

    def start(self, user=None, rows=None, tpl=None):
        self.client.force_login(user or self.author)
        r = self.client.post(reverse("certs:home"), {"template": (tpl or self.tpl).pk, "title": "دورهٔ هوش مصنوعی",
                                                      "excel_file": xlsx_file(rows or PEOPLE)})
        self.assertEqual(r.status_code, 302, getattr(r, "context", None) and r.context["form"].errors)
        return int(r["Location"].rstrip("/").split("/")[-1])

    def ready(self, pk, **extra):
        data = {"title": "دورهٔ هوش مصنوعی", "issue_date": "2026-12-01",
                "name_pattern": "{نام} {نام خانوادگی}", "national_col": "کد ملی", "personnel_col": "کد پرسنلی",
                "lookup_mode": "either", **extra}
        job = services.Job.load(pk, self.author)
        for i, m in enumerate(job.mapping_state()):
            data[f"var_{i}"], data[f"col_{i}"] = m["var"], m["column"]
        self.client.post(reverse("certs:project_settings", args=[pk]), data)
        return services.Job.load(pk, self.author)

    def test_project_persists_participants_in_db(self):
        pk = self.start()
        job = services.Job.load(pk, self.author)
        self.assertEqual(job.row_count, 3)
        self.assertEqual(job.project.owner_id, self.author.pk)
        self.assertEqual((job.project.national_col, job.project.personnel_col), ("کد ملی", "کد پرسنلی"))
        self.assertTrue(job.participants()[0].national_key)

    def test_upload_without_any_identifier_column_rejected(self):
        self.client.force_login(self.author)
        r = self.client.post(reverse("certs:home"), {"template": self.tpl.pk, "title": "x",
                                                      "excel_file": xlsx_file([["نام"], ["علی"]])})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(CertProject.objects.exists())

    def test_either_identifier_is_enough_and_both_allowed(self):
        rows = [["نام", "نام خانوادگی", "کد پرسنلی", "کد ملی"],
                ["الف", "یک", 1, "0499370899"],        # هر دو
                ["ب", "دو", 2, ""],                    # فقط پرسنلی
                ["ج", "سه", "", "0067749828"]]         # فقط ملی
        job = services.Job.load(self.start(rows=rows), self.author)
        self.assertFalse(any(r.has_error for r in job.rows()), [r.problems for r in job.rows()])

    def test_no_identifier_in_row_is_error_and_duplicates_independent(self):
        rows = [["نام", "نام خانوادگی", "کد پرسنلی", "کد ملی"],
                ["الف", "یک", 1, "0499370899"],
                ["ب", "دو", 1, "0067749828"],          # پرسنلی تکراری
                ["ج", "سه", 3, "0499370899"],          # ملی تکراری
                ["د", "چهار", "", ""]]                 # هیچ‌کدام
        job = services.Job.load(self.start(rows=rows), self.author)
        msgs = {r.n: " ".join(p["m"] for p in r.problems if p["l"] == "error") for r in job.rows()}
        self.assertIn("پرسنلی تکراری", msgs[1] + msgs[2])
        self.assertIn("کد ملی تکراری", msgs[1] + msgs[3])
        self.assertIn("حداقل یکی", msgs[4])
        self.assertTrue(job.blockers())

    def test_empty_variable_is_warning_not_error_and_ignorable(self):
        job = services.Job.load(self.start(), self.author)
        r3 = job.row(3)
        self.assertTrue(any(p["l"] == "warn" for p in r3.problems))
        self.assertFalse(r3.has_error)
        job.update(ignore_warnings=True)
        self.assertEqual(job.row(3).problems, [])

    def test_activation_issues_certificates_and_locks(self):
        pk = self.start()
        job = self.ready(pk)
        self.assertEqual(job.blockers(), [], job.blockers())
        r = self.client.post(reverse("certs:project_activate", args=[pk]))
        self.assertEqual(r.status_code, 302)
        job = services.Job.load(pk, self.author)
        self.assertEqual(job.project.status, "active")
        certs = list(job.project.certificates.order_by("serial"))
        self.assertEqual(len(certs), 3)
        self.assertEqual(certs[0].serial, "CERT-1405-0001")
        self.assertEqual(len({c.verify_id for c in certs}), 3)
        # قفل: قالب، اکسل و تنظیمات
        self.assertEqual(self.client.post(reverse("certs:template_save", args=[self.tpl.pk]),
                                          data=json.dumps({"elements": []}), content_type="application/json").status_code, 409)
        self.client.post(reverse("certs:project_excel", args=[pk]), {"excel_file": xlsx_file(PEOPLE)})
        self.assertEqual(services.Job.load(pk, self.author).row_count, 3)
        self.assertEqual(self.client.post(reverse("certs:project_delete", args=[pk])).status_code, 302)
        self.assertTrue(CertProject.objects.filter(pk=pk).exists())

    def test_serials_are_automatic_and_never_clash_across_projects(self):
        pk1 = self.start()
        self.ready(pk1)
        self.client.post(reverse("certs:project_activate", args=[pk1]))
        pk2 = self.start()
        self.ready(pk2)
        self.client.post(reverse("certs:project_activate", args=[pk2]))
        p1, p2 = CertProject.objects.get(pk=pk1), CertProject.objects.get(pk=pk2)
        self.assertEqual((p1.status, p2.status), ("active", "active"))
        self.assertEqual(list(p1.certificates.order_by("serial").values_list("serial", flat=True)), ["CERT-1405-0001", "CERT-1405-0002", "CERT-1405-0003"])
        self.assertEqual(list(p2.certificates.order_by("serial").values_list("serial", flat=True)), ["CERT-1405-0004", "CERT-1405-0005", "CERT-1405-0006"])

    def test_deleted_project_numbers_are_never_reused(self):
        pk1 = self.start()
        self.ready(pk1)
        self.client.post(reverse("certs:project_activate", args=[pk1]))
        self.client.post(reverse("certs:project_status", args=[pk1]), {"action": "deactivate"})
        self.assertEqual(self.client.post(reverse("certs:project_delete", args=[pk1])).status_code, 302)
        self.assertFalse(Certificate.objects.exists())
        pk2 = self.start()
        self.ready(pk2)
        self.client.post(reverse("certs:project_activate", args=[pk2]))
        self.assertEqual(list(CertProject.objects.get(pk=pk2).certificates.order_by("serial").values_list("serial", flat=True)),
                         ["CERT-1405-0004", "CERT-1405-0005", "CERT-1405-0006"])

    def _active(self):
        pk = self.start()
        self.ready(pk)
        self.client.post(reverse("certs:project_activate", args=[pk]))
        return CertProject.objects.get(pk=pk)

    def test_public_receipt_by_national_or_personnel_and_downloads(self):
        proj = self._active()
        self.client.logout()
        url = reverse("certificates:receipt", args=[proj.public_slug])
        self.assertEqual(self.client.get(url).status_code, 200)
        r = self.client.post(url, {"code": "۰۴۹۹۳۷۰۸۹۹"})   # ارقام فارسی
        self.assertRedirects(r, reverse("certificates:receipt_result", args=[proj.public_slug]), fetch_redirect_response=False)
        page = self.client.get(reverse("certificates:receipt_result", args=[proj.public_slug]))
        self.assertContains(page, "CERT-۱۴۰۵-۰۰۰۱")
        self.assertNotContains(page, "0499370899")
        img = self.client.get(reverse("certificates:receipt_image", args=[proj.public_slug]))
        self.assertEqual(img["Content-Type"], "image/jpeg")
        png = self.client.get(reverse("certificates:receipt_download", args=[proj.public_slug, "png"]))
        self.assertEqual(png["Content-Type"], "image/png")
        self.assertTrue(b"".join(png.streaming_content).startswith(b"\x89PNG"))
        pdf = self.client.get(reverse("certificates:receipt_download", args=[proj.public_slug, "pdf"]))
        self.assertTrue(b"".join(pdf.streaming_content).startswith(b"%PDF"))
        # دومی با شمارهٔ پرسنلی
        self.client.cookies.clear()
        r = self.client.post(url, {"code": "1002"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(proj.access_logs.filter(kind="dl_pdf").count(), 1)
        self.assertEqual(self.client.get(reverse("certificates:receipt_result", args=[proj.public_slug])).context["name"], "مریم احمدی")

    def test_receipt_downloads_need_prior_lookup(self):
        proj = self._active()
        self.client.logout()
        for name, args in (("receipt_image", [proj.public_slug]), ("receipt_download", [proj.public_slug, "pdf"])):
            self.assertEqual(self.client.get(reverse(f"certificates:{name}", args=args)).status_code, 404)
        r = self.client.get(reverse("certificates:receipt_result", args=[proj.public_slug]))
        self.assertEqual(r.status_code, 302)

    def test_receipt_unknown_code_generic_error_and_lockout(self):
        proj = self._active()
        self.client.logout()
        url = reverse("certificates:receipt", args=[proj.public_slug])
        for _ in range(6):
            r = self.client.post(url, {"code": "9999999999"})
            self.assertContains(r, "پیدا نشد")
        r = self.client.post(url, {"code": "0499370899"})     # حتی کد درست هم قفل است
        self.assertEqual(r.status_code, 429)

    def test_receipt_closed_when_inactive_and_unknown_slug_404(self):
        proj = self._active()
        self.client.force_login(self.author)
        self.client.post(reverse("certs:project_status", args=[proj.pk]), {"action": "deactivate"})
        self.client.logout()
        url = reverse("certificates:receipt", args=[proj.public_slug])
        self.assertContains(self.client.get(url), "فعال نیست")
        self.client.post(url, {"code": "0499370899"})
        self.assertEqual(self.client.get(reverse("certificates:receipt_result", args=[proj.public_slug])).status_code, 302)
        self.assertEqual(self.client.get(reverse("certificates:receipt", args=["nope"])).status_code, 404)

    def test_verify_valid_then_revoked_hides_sensitive(self):
        proj = self._active()
        cert = proj.certificates.get(serial="CERT-1405-0001")
        self.client.logout()
        url = reverse("certificates:verify", args=[cert.verify_id])
        r = self.client.get(url)
        self.assertContains(r, "این گواهی معتبر است")
        self.assertContains(r, "علی رضایی")
        for secret in ("0499370899", "1001"):
            self.assertNotContains(r, secret)
        self.client.force_login(self.author)
        self.client.post(reverse("certs:cert_revoke", args=[proj.pk, cert.participant.row_no]), {"action": "revoke", "reason": "اشتباه"})
        self.client.logout()
        r = self.client.get(url)
        self.assertContains(r, "باطل شده")
        self.assertNotContains(r, "این گواهی معتبر است")
        # فرد باطل‌شده نمی‌تواند دانلود کند
        self.client.post(reverse("certificates:receipt", args=[proj.public_slug]), {"code": "0499370899"})
        self.assertEqual(self.client.get(reverse("certificates:receipt_download", args=[proj.public_slug, "pdf"])).status_code, 404)

    def test_verify_unknown_and_preview_ids(self):
        r = self.client.get(reverse("certificates:verify", args=["A" * 22]))
        self.assertEqual(r.status_code, 404)
        self.assertContains(self.client.get(reverse("certificates:verify", args=["preview"])), "نمونه", status_code=200)

    def test_row_edit_and_cannot_skip_issued(self):
        proj = self._active()
        self.client.force_login(self.author)
        r = self.client.post(reverse("certs:project_row_edit", args=[proj.pk, 1]),
                             {"c0": "علیرضا", "c1": "رضایی", "c2": "1001", "c3": "0499370899"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(proj.participants.get(row_no=1).name, "علیرضا رضایی")
        self.client.post(reverse("certs:project_rows", args=[proj.pk]), {"action": "skip", "n": 1})
        self.assertFalse(proj.participants.get(row_no=1).skipped)

    def test_preview_is_jpeg_and_not_cached(self):
        pk = self.start()
        r = self.client.get(reverse("certs:project_preview", args=[pk, 1]))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Content-Type"], "image/jpeg")
        self.assertIn("no-store", r["Cache-Control"])

    def test_admin_can_revoke_and_edit_others_project(self):
        proj = self._active()
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("certs:project", args=[proj.pk])).status_code, 200)
        self.client.post(reverse("certs:cert_revoke", args=[proj.pk, 2]), {"action": "revoke"})
        self.assertEqual(proj.certificates.get(participant__row_no=2).status, "revoked")

    def test_template_in_use_cannot_be_deleted(self):
        self.start()
        self.client.force_login(self.author)
        self.client.post(reverse("certs:template_delete", args=[self.tpl.pk]))
        self.assertTrue(CertTemplate.objects.filter(pk=self.tpl.pk).exists())

    def test_settings_mapping_and_guess_requires_confirmation(self):
        pk = self.start()
        job = services.Job.load(pk, self.author)
        self.assertTrue(any(m["kind"] == "exact" for m in job.mapping_state()))
        job = self.ready(pk)
        self.assertEqual(job.blockers(), [])

    def test_bad_upload_shows_error_no_project(self):
        self.client.force_login(self.author)
        r = self.client.post(reverse("certs:home"), {"template": self.tpl.pk, "title": "x",
                                                      "excel_file": SimpleUploadedFile("a.xlsx", b"not excel")})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(CertProject.objects.exists())

    def test_qr_link_in_render_verifies(self):
        proj = self._active()
        job = services.Job.load(proj.pk, self.author)
        row = job.row(1)
        self.assertTrue(row.verify_id)
        self.assertIn(row.verify_id, services.verify_url(services.token_for(job, row)))


class DesignerTests(Base):
    def setUp(self):
        super().setUp()
        self.allow(self.author)
        self.tpl = self.make_template(user=self.author, with_design=False)
        self.client.force_login(self.author)

    def post(self, name, data, pk=None):
        return self.client.post(reverse(name, args=[pk or self.tpl.pk]), json.dumps(data), content_type="application/json")

    def test_save_and_preview(self):
        els = [{"id": "a", "type": "text", "x": .5, "y": .5, "w": .5, "h": .1, "size": .05, "paras": [{"a": "center", "r": [{"t": "سلام ", "b": 1}, {"t": "{نام}", "u": 1}]}]}]
        r = self.post("certs:template_save", {"elements": els})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["ok"])
        self.tpl.refresh_from_db()
        self.assertEqual(self.tpl.variables, ["نام"])
        self.assertEqual(self.tpl.version, 2)
        r = self.post("certs:template_preview", {"elements": els})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Content-Type"], "image/jpeg")

    def test_save_rejects_garbage_and_inactive_signer(self):
        self.assertEqual(self.post("certs:template_save", {"elements": [{"type": "x"}]}).status_code, 400)
        s = self.make_signer()
        s.is_active = False
        s.save()
        r = self.post("certs:template_save", {"elements": [{"type": "signature", "signer": s.pk}]})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.client.post(reverse("certs:template_save", args=[self.tpl.pk]), "not json", content_type="application/json").status_code, 400)

    def test_designer_page_loads_with_data(self):
        r = self.client.get(reverse("certs:template_design", args=[self.tpl.pk]))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "designer-data")

    def test_duplicate_template(self):
        r = self.client.post(reverse("certs:template_duplicate", args=[self.tpl.pk]))
        self.assertEqual(r.status_code, 302)
        self.assertEqual(CertTemplate.objects.count(), 2)
        copy = CertTemplate.objects.exclude(pk=self.tpl.pk).get()
        self.assertNotEqual(copy.background.name, self.tpl.background.name)

    def test_csrf_enforced_on_save(self):
        from django.test import Client

        c = Client(enforce_csrf_checks=True)
        c.force_login(self.author)
        r = c.post(reverse("certs:template_save", args=[self.tpl.pk]), json.dumps({"elements": []}), content_type="application/json")
        self.assertEqual(r.status_code, 403)


class SignerImageTests(Base):
    def test_white_background_removed_and_cropped(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        from . import images

        im = Image.new("RGB", (400, 200), "white")
        ImageDraw.Draw(im).line([(100, 100), (300, 100)], fill="black", width=8)
        buf = io.BytesIO()
        im.save(buf, "JPEG")
        f = SimpleUploadedFile("s.jpg", buf.getvalue())
        out = images.process_signature(f)
        res = Image.open(io.BytesIO(out.read()))
        self.assertEqual(res.mode, "RGBA")
        self.assertLess(res.width, 300)                                   # حاشیه بریده شد
        self.assertEqual(res.getchannel("A").getextrema()[0], 0)          # زمینه شفاف

    def test_rejects_non_image(self):
        from . import images

        with self.assertRaises(images.ImageProblem):
            images.process_signature(SimpleUploadedFile("s.png", b"<?php evil ?>"))

    def test_admin_signer_crud(self):
        self.client.force_login(self.admin)
        buf = io.BytesIO()
        Image.new("RGB", (300, 120), "white").save(buf, "PNG")
        r = self.client.post(reverse("certs:signer_new"), {"name": "الف", "title": "مدیر", "is_active": "on", "remove_bg": "on",
                                                          "signature_file": SimpleUploadedFile("s.png", buf.getvalue())})
        self.assertEqual(r.status_code, 302, getattr(r, "context", None) and r.context["form"].errors)
        self.assertEqual(Signer.objects.count(), 1)


# ───────────────────────── مراحل ساخت پروژه (wizard) ─────────────────────────
class WizardTests(Base):
    def setUp(self):
        super().setUp()
        self.allow(self.author)
        self.signer = self.make_signer()
        self.tpl = self.make_template(user=self.author, signer=self.signer)
        self.client.force_login(self.author)

    def new(self, rows=None, title="دورهٔ آزمایشی"):
        r = self.client.post(reverse("certs:project_new"), {"title": title, "excel_file": xlsx_file(rows or PEOPLE)})
        self.assertEqual(r.status_code, 302, getattr(r, "context", None) and r.context["form"].errors)
        return r

    def step(self, pk, name):
        return self.client.get(reverse("certs:step", args=[pk, name]))

    def test_new_project_needs_no_template_and_lands_on_data_step(self):
        self.assertEqual(self.client.get(reverse("certs:project_new")).status_code, 200)
        r = self.new()
        proj = CertProject.objects.get()
        self.assertIsNone(proj.template)
        self.assertEqual(proj.owner_id, self.author.pk)
        self.assertEqual(r["Location"], reverse("certs:step", args=[proj.pk, "data"]))
        self.assertEqual(self.step(proj.pk, "data").status_code, 200)

    def test_new_project_without_identifier_column_rejected(self):
        r = self.client.post(reverse("certs:project_new"), {"title": "x", "excel_file": xlsx_file([["نام"], ["علی"]])})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(CertProject.objects.exists())

    def test_data_step_reports_duplicates_and_blocks_next(self):
        rows = [["نام", "نام خانوادگی", "کد پرسنلی", "کد ملی"],
                ["الف", "یک", 1, "0499370899"], ["ب", "دو", 2, "0499370899"], ["ج", "سه", 3, "0067749828"]]
        self.new(rows)
        proj = CertProject.objects.get()
        r = self.step(proj.pk, "data")
        self.assertEqual(r.context["uniq"]["dup_nat"], 2)
        self.assertEqual(r.context["n_dup"], 2)
        self.assertTrue(r.context["groups"]["data"])
        self.assertNotContains(r, reverse("certs:step", args=[proj.pk, "template"]) + '">مرحلهٔ بعد')   # دکمهٔ مرحلهٔ بعد غیرفعال است
        # فیلتر «تکراری»
        r = self.client.get(reverse("certs:step", args=[proj.pk, "data"]) + "?f=dup")
        self.assertEqual({x.n for x in r.context["rows"]}, {1, 2})
        # با کنار گذاشتن یکی از دو ردیف، مانع برطرف می‌شود
        self.client.post(reverse("certs:project_rows", args=[proj.pk]), {"action": "skip", "n": 2,
                         "next": reverse("certs:step", args=[proj.pk, "data"])})
        self.assertEqual(self.step(proj.pk, "data").context["groups"]["data"], [])

    def test_project_url_redirects_to_current_step(self):
        self.new()
        proj = CertProject.objects.get()
        r = self.client.get(reverse("certs:project", args=[proj.pk]))     # داده سالم، قالب نیست → مرحلهٔ قالب
        self.assertEqual(r["Location"], reverse("certs:step", args=[proj.pk, "template"]))
        self.client.post(reverse("certs:project_template", args=[proj.pk]), {"template": self.tpl.pk})
        self.assertEqual(self.client.get(reverse("certs:project", args=[proj.pk]))["Location"],
                         reverse("certs:step", args=[proj.pk, "publish"]))   # ستون‌ها خودکار تطبیق شد
        self.assertEqual(self.step(proj.pk, "template").status_code, 200)
        self.assertEqual(self.step(proj.pk, "publish").status_code, 200)
        # با ردیف تکراری به مرحلهٔ داده برمی‌گردد
        services.Job.load(proj.pk, self.author).update_row(3, {"کد ملی": "0499370899"})
        self.assertEqual(self.client.get(reverse("certs:project", args=[proj.pk]))["Location"],
                         reverse("certs:step", args=[proj.pk, "data"]))

    def test_select_template_resets_mapping_and_checks_ownership(self):
        self.new()
        proj = CertProject.objects.get()
        proj.column_map = {"x": "y"}
        proj.save()
        other = self.make_template(user=self.admin)
        r = self.client.post(reverse("certs:project_template", args=[proj.pk]), {"template": other.pk})
        self.assertEqual(r.status_code, 404)             # قالب دیگران
        self.client.post(reverse("certs:project_template", args=[proj.pk]), {"template": self.tpl.pk})
        proj.refresh_from_db()
        self.assertEqual(proj.template_id, self.tpl.pk)
        self.assertEqual(proj.column_map, {})
        self.client.force_login(self.author2)
        self.allow(self.author2)
        self.assertEqual(self.client.post(reverse("certs:project_template", args=[proj.pk]), {"template": self.tpl.pk}).status_code, 404)
        self.assertEqual(self.step(proj.pk, "data").status_code, 404)

    def test_step_post_changes_only_its_own_fields(self):
        self.new()
        proj = CertProject.objects.get()
        url = reverse("certs:project_settings", args=[proj.pk])
        self.client.post(url, {"step": "publish", "title": "عنوان نو", "letter_mode": "fixed", "letter_number": "556575",
                               "letter_serial": "۲۱", "letter_serial_increment": "on",
                               "issue_date": "2026-12-01", "ignore_warnings": "on", "lookup_mode": "national"})
        proj.refresh_from_db()
        self.assertEqual((proj.title, proj.letter_number, proj.letter_serial, proj.letter_serial_increment), ("عنوان نو", "556575", "21", True))
        self.assertFalse(proj.ignore_warnings)           # فیلد مرحلهٔ دیگر دست نخورد
        self.assertEqual(proj.lookup_mode, "either")
        self.assertEqual((proj.national_col, proj.personnel_col), ("کد ملی", "کد پرسنلی"))
        self.client.post(url, {"step": "data", "national_col": "کد ملی", "personnel_col": "", "lookup_mode": "national",
                               "name_pattern": "{نام}", "ignore_warnings": "on", "letter_serial": "999"})
        proj.refresh_from_db()
        self.assertEqual((proj.lookup_mode, proj.personnel_col, proj.ignore_warnings), ("national", "", True))
        self.assertEqual((proj.letter_serial, proj.letter_serial_increment), ("21", True))   # مرحلهٔ داده شمارهٔ نامه را عوض نمی‌کند
        self.assertEqual(proj.issue_date.isoformat(), "2026-12-01")

    def test_data_step_requires_an_identifier_column(self):
        self.new()
        proj = CertProject.objects.get()
        self.client.post(reverse("certs:project_settings", args=[proj.pk]),
                         {"step": "data", "national_col": "", "personnel_col": "", "lookup_mode": "either"})
        proj.refresh_from_db()
        self.assertEqual(proj.national_col, "کد ملی")    # رد شد و تغییری ذخیره نشد

    def test_full_wizard_to_publish(self):
        self.new()
        proj = CertProject.objects.get()
        services.Job.load(proj.pk, self.author).set_skipped([3], True)
        self.client.post(reverse("certs:project_template", args=[proj.pk]), {"template": self.tpl.pk})
        job = services.Job.load(proj.pk, self.author)
        data = {"step": "template"}
        for i, m in enumerate(job.mapping_state()):
            data[f"var_{i}"], data[f"col_{i}"] = m["var"], m["column"]
        self.client.post(reverse("certs:project_settings", args=[proj.pk]), data)
        r = self.step(proj.pk, "publish")
        self.assertEqual(r.status_code, 200, r.context and r.context["blockers"])
        self.assertEqual(r.context["blockers"], [])
        # فعال‌سازی از همان فرم تنظیمات (ذخیره + فعال‌سازی)
        r = self.client.post(reverse("certs:project_activate", args=[proj.pk]), {
            "step": "publish", "title": "عنوان نهایی", "issue_date": "2026-12-02"})
        self.assertEqual(r.status_code, 302)
        proj.refresh_from_db()
        self.assertEqual((proj.status, proj.title), ("active", "عنوان نهایی"))
        self.assertEqual(proj.certificates.count(), 2)
        self.assertTrue(proj.certificates.filter(serial="CERT-1405-0001").exists())
        # پروژهٔ فعال: مراحل به صفحهٔ مدیریت می‌روند و صفحهٔ مدیریت باز می‌شود
        self.assertEqual(self.step(proj.pk, "data")["Location"], reverse("certs:project", args=[proj.pk]))
        self.assertEqual(self.client.get(reverse("certs:project", args=[proj.pk])).status_code, 200)

    def test_activate_from_publish_step_with_bad_input_does_not_activate(self):
        self.new()
        proj = CertProject.objects.get()
        r = self.client.post(reverse("certs:project_activate", args=[proj.pk]), {"step": "publish", "title": "x", "issue_date": "نامعتبر"})
        self.assertEqual(r["Location"], reverse("certs:step", args=[proj.pk, "publish"]))
        proj.refresh_from_db()
        self.assertNotEqual(proj.status, "active")

    def test_template_created_from_wizard_attaches_to_project(self):
        self.new()
        proj = CertProject.objects.get()
        buf = io.BytesIO()
        Image.new("RGB", (1200, 850), "white").save(buf, "PNG")
        r = self.client.post(reverse("certs:template_new") + f"?project={proj.pk}", {
            "title": "قالب نو", "kind": "certificate", "is_active": "on",
            "background_file": SimpleUploadedFile("b.png", buf.getvalue(), content_type="image/png")})
        self.assertEqual(r.status_code, 302, getattr(r, "context", None) and r.context["form"].errors)
        proj.refresh_from_db()
        self.assertEqual(proj.template.title, "قالب نو")
        self.assertIn(f"?project={proj.pk}", r["Location"])

    def test_next_param_only_accepts_internal_dashboard_urls(self):
        self.new()
        proj = CertProject.objects.get()
        url = reverse("certs:project_settings", args=[proj.pk])
        r = self.client.post(url, {"step": "data", "national_col": "کد ملی", "personnel_col": "کد پرسنلی",
                                   "lookup_mode": "either", "next": "https://evil.example/"})
        self.assertEqual(r["Location"], reverse("certs:step", args=[proj.pk, "data"]))
        r = self.client.post(url, {"step": "data", "national_col": "کد ملی", "personnel_col": "کد پرسنلی",
                                   "lookup_mode": "either", "next": "//evil.example/"})
        self.assertEqual(r["Location"], reverse("certs:step", args=[proj.pk, "data"]))

    def test_unknown_step_is_404_and_locked_project_cannot_change_template(self):
        self.new()
        proj = CertProject.objects.get()
        self.assertEqual(self.step(proj.pk, "nope").status_code, 404)
        proj.status = "active"
        proj.save()
        r = self.client.post(reverse("certs:project_template", args=[proj.pk]), {"template": self.tpl.pk})
        self.assertEqual(r.status_code, 302)
        proj.refresh_from_db()
        self.assertIsNone(proj.template)

    def test_blocker_groups_are_split_by_step(self):
        rows = [["نام", "نام خانوادگی", "کد پرسنلی", "کد ملی"], ["الف", "یک", 1, "0499370899"], ["ب", "دو", 2, "0499370899"]]
        self.new(rows)
        job = services.Job.load(CertProject.objects.get().pk, self.author)
        g = job.blocker_groups()
        self.assertTrue(g["data"])                       # کد ملی تکراری
        self.assertTrue(any("قالب" in b for b in g["template"]))
        self.assertEqual(g["issue"], [])
        self.assertEqual(job.blockers(), g["data"] + g["template"] + g["issue"])


# ───────────────────────── «گواهی‌های من» (جست‌وجوی سراسری) ─────────────────────────
class PortalTests(Base):
    """کمک‌های start/ready را از FlowTests قرض می‌گیرد (بدون اجرای دوبارهٔ تست‌های آن)."""

    start = FlowTests.start
    ready = FlowTests.ready

    def setUp(self):
        super().setUp()
        self.allow(self.author)
        self.signer = self.make_signer()
        self.tpl = self.make_template(user=self.author, signer=self.signer)

    def _project(self, title, rows=None, **extra):
        pk = self.start(rows=rows)
        self.ready(pk, title=title, **extra)
        self.client.post(reverse("certs:project_activate", args=[pk]))
        proj = CertProject.objects.get(pk=pk)
        self.assertEqual(proj.status, "active", services.Job.load(pk, self.author).blockers())
        return proj

    def _two_projects(self):
        a = self._project("دورهٔ هوش مصنوعی")
        b = self._project("کارگاه امنیت / سایبری")
        self.client.logout()
        return a, b

    def test_lookup_returns_all_projects_for_person(self):
        a, b = self._two_projects()
        r = self.client.post(reverse("certificates:my"), {"code": "۰۴۹۹۳۷۰۸۹۹"})
        self.assertRedirects(r, reverse("certificates:my_list"), fetch_redirect_response=False)
        page = self.client.get(reverse("certificates:my_list"))
        self.assertEqual(len(page.context["items"]), 2)
        self.assertContains(page, "دورهٔ هوش مصنوعی")
        self.assertContains(page, "کارگاه امنیت / سایبری")
        self.assertContains(page, "CERT-۱۴۰۵-۰۰۰۱")      # علی در پروژهٔ اول
        self.assertContains(page, "CERT-۱۴۰۵-۰۰۰۴")      # و در پروژهٔ دوم (شمارنده ادامه می‌یابد)
        self.assertContains(page, reverse("certificates:my_zip", args=["pdf"]))
        self.assertNotContains(page, "0499370899")
        self.assertEqual(a.access_logs.filter(kind="receipt_ok").count(), 1)

    def test_personnel_number_works_and_is_person_specific(self):
        self._two_projects()
        self.client.post(reverse("certificates:my"), {"code": "1002"})
        items = self.client.get(reverse("certificates:my_list")).context["items"]
        self.assertEqual({i["name"] for i in items}, {"مریم احمدی"})
        self.assertEqual(len(items), 2)

    @override_settings(CERT_PORTAL_ALLOW_PERSONNEL=False)
    def test_personnel_can_be_disabled_globally(self):
        self._two_projects()
        r = self.client.post(reverse("certificates:my"), {"code": "1002"})
        self.assertContains(r, "پیدا نشد")
        r = self.client.post(reverse("certificates:my"), {"code": "0067749828"})
        self.assertEqual(r.status_code, 302)

    def test_only_active_projects_and_project_lookup_mode_respected(self):
        a = self._project("دورهٔ فقط کد ملی", lookup_mode="national")
        b = self._project("دورهٔ آزاد")
        self.client.force_login(self.author)
        self.client.post(reverse("certs:project_status", args=[b.pk]), {"action": "deactivate"})
        self.client.logout()
        r = self.client.post(reverse("certificates:my"), {"code": "1001"})         # پرسنلی: A فقط ملی، B غیرفعال
        self.assertContains(r, "پیدا نشد")
        self.client.post(reverse("certificates:my"), {"code": "0499370899"})
        items = self.client.get(reverse("certificates:my_list")).context["items"]
        self.assertEqual([i["project"].pk for i in items], [a.pk])

    def test_ambiguous_match_inside_a_project_is_hidden(self):
        proj = self._project("دورهٔ مبهم")
        from .models import Participant
        p = Participant.objects.filter(project=proj, personnel_key="1001").first()
        other = Participant.objects.filter(project=proj).exclude(pk=p.pk, ).first()
        Participant.objects.filter(pk=other.pk).update(personnel_key="1001")        # دو نفر با یک شمارهٔ پرسنلی
        self.client.logout()
        r = self.client.post(reverse("certificates:my"), {"code": "1001"})
        self.assertContains(r, "پیدا نشد")

    def test_results_need_prior_lookup(self):
        self._two_projects()
        self.assertEqual(self.client.get(reverse("certificates:my_list")).status_code, 302)
        for name, args in (("my_thumb", ["x" * 22]), ("my_image", ["x" * 22]), ("my_detail", ["x" * 22]),
                           ("my_download", ["x" * 22, "pdf"]), ("my_zip", ["pdf"])):
            self.assertEqual(self.client.get(reverse(f"certificates:{name}", args=args)).status_code, 404, name)

    def test_downloads_named_after_course_and_zip(self):
        a, b = self._two_projects()
        self.client.post(reverse("certificates:my"), {"code": "0499370899"})
        cert = a.certificates.first()
        pdf = self.client.get(reverse("certificates:my_download", args=[cert.verify_id, "pdf"]))
        self.assertTrue(b"".join(pdf.streaming_content).startswith(b"%PDF"))
        disp = pdf["Content-Disposition"]
        self.assertIn("attachment", disp)
        from urllib.parse import quote
        self.assertIn(quote("دورهٔ هوش مصنوعی.pdf"), disp)
        png = self.client.get(reverse("certificates:my_download", args=[cert.verify_id, "png"]))
        self.assertTrue(b"".join(png.streaming_content).startswith(b"\x89PNG"))
        self.assertEqual(self.client.get(reverse("certificates:my_thumb", args=[cert.verify_id]))["Content-Type"], "image/jpeg")
        self.assertEqual(self.client.get(reverse("certificates:my_image", args=[cert.verify_id]))["Content-Type"], "image/jpeg")
        self.assertContains(self.client.get(reverse("certificates:my_detail", args=[cert.verify_id])), "دانلود PDF")
        z = self.client.get(reverse("certificates:my_zip", args=["pdf"]))
        self.assertEqual(z["Content-Type"], "application/zip")
        zf = zipfile.ZipFile(io.BytesIO(b"".join(z.streaming_content)))
        names = sorted(zf.namelist())
        self.assertEqual(names, sorted(["دورهٔ هوش مصنوعی.pdf", "کارگاه امنیت سایبری.pdf"]))   # «/» از نام فایل حذف می‌شود
        self.assertTrue(all(zf.read(n).startswith(b"%PDF") for n in names))
        self.assertEqual(self.client.get(reverse("certificates:my_zip", args=["exe"])).status_code, 404)

    def test_same_title_in_zip_gets_serial_suffix(self):
        self._project("دورهٔ تکراری")
        self._project("دورهٔ تکراری")
        self.client.logout()
        self.client.post(reverse("certificates:my"), {"code": "0499370899"})
        z = self.client.get(reverse("certificates:my_zip", args=["png"]))
        names = zipfile.ZipFile(io.BytesIO(b"".join(z.streaming_content))).namelist()
        self.assertEqual(len(names), 2)
        self.assertEqual(len(set(names)), 2)

    def test_revoked_certificate_listed_but_not_downloadable(self):
        a, b = self._two_projects()
        from .models import Certificate
        cert = Certificate.objects.filter(project=a, participant__national_key="0499370899").first()
        services.set_certificate_status(cert, self.admin, True, "اشتباه")
        self.client.post(reverse("certificates:my"), {"code": "0499370899"})
        page = self.client.get(reverse("certificates:my_list"))
        self.assertContains(page, "باطل شده")
        self.assertEqual(self.client.get(reverse("certificates:my_download", args=[cert.verify_id, "pdf"])).status_code, 404)
        z = self.client.get(reverse("certificates:my_zip", args=["pdf"]))
        self.assertEqual(len(zipfile.ZipFile(io.BytesIO(b"".join(z.streaming_content))).namelist()), 1)

    def test_unknown_code_generic_error_and_lockout(self):
        self._two_projects()
        url = reverse("certificates:my")
        for _ in range(6):
            self.assertContains(self.client.post(url, {"code": "9999999999"}), "پیدا نشد")
        self.assertEqual(self.client.post(url, {"code": "0499370899"}).status_code, 429)

    def test_form_get_clears_previous_result_and_short_code_rejected(self):
        self._two_projects()
        self.client.post(reverse("certificates:my"), {"code": "0499370899"})
        self.assertEqual(self.client.get(reverse("certificates:my_list")).status_code, 200)
        self.client.get(reverse("certificates:my"))
        self.assertEqual(self.client.get(reverse("certificates:my_list")).status_code, 302)
        self.assertContains(self.client.post(reverse("certificates:my"), {"code": "12"}), "پیدا نشد")

    def test_result_expires(self):
        self._two_projects()
        self.client.post(reverse("certificates:my"), {"code": "0499370899"})
        s = self.client.session
        s["cert_my"]["t"] = int(time.time()) - 31 * 60
        s.save()
        self.assertEqual(self.client.get(reverse("certificates:my_list")).status_code, 302)

    def test_home_has_button_and_dashboard_shows_portal_link(self):
        r = self.client.get(reverse("core:home"))
        self.assertContains(r, reverse("certificates:my"))
        proj = self._project("دورهٔ لینک")
        self.client.force_login(self.author)
        page = self.client.get(reverse("certs:project", args=[proj.pk]))
        self.assertContains(page, reverse("certificates:my"))


# ───────────────────────── طراح دو مرحله‌ای: شمارهٔ نامه، امضای خود کاربر، قالب آماده ─────────────────────────
class TwoStepDesignerTests(Base):
    def setUp(self):
        super().setUp()
        self.allow(self.author)
        self.tpl = self.make_template(user=self.author)
        self.client.force_login(self.author)

    def test_builtin_has_letter_number_and_not_external(self):
        self.assertIn("شماره نامه", design.BUILTIN_VARIABLES)
        els = [{"type": "text", "paras": [{"r": [{"t": "نامه {شماره نامه} {نام}"}]}]}]
        cleaned, err = design.clean_design(els, family_names(), default_family(), None)
        self.assertIsNone(err)
        self.assertEqual(design.external_variables(cleaned), ["نام"])

    def test_strip_excel_elements_keeps_builtins_signature_qr(self):
        sg = self.make_signer(user=self.author)
        els = [
            {"id": "a", "type": "text", "paras": [{"r": [{"t": "{نام}"}]}]},
            {"id": "b", "type": "text", "paras": [{"r": [{"t": "شماره {شماره نامه}"}]}]},
            {"id": "c", "type": "text", "paras": [{"r": [{"t": "ثابت"}]}]},
            {"id": "d", "type": "text", "paras": [{"r": [{"t": "{تاریخ صدور} و {ستون}"}]}]},
            {"id": "q", "type": "qr", "x": .5, "y": .5, "w": .1, "h": .1},
            {"id": "s", "type": "signature", "signer": sg.pk, "x": .5, "y": .5, "w": .2, "h": .1},
        ]
        cleaned, err = design.clean_design(els, family_names(), default_family(), None)
        self.assertIsNone(err)
        kept = {e["id"] for e in design.strip_excel_elements(cleaned)}
        self.assertEqual(kept, {"b", "c", "q", "s"})

    def test_own_signers_only_even_for_admin(self):
        mine = self.make_signer("مال ادمین", user=self.admin)
        other = self.make_signer("مال همکار", user=self.author)
        self.assertEqual(set(cperms.own_signers_for(self.admin)), {mine})
        self.assertEqual(set(cperms.signers_for(self.admin)), {mine, other})   # مدیریت همه می‌ماند
        self.client.force_login(self.admin)
        r = self.client.get(reverse("certs:template_design", args=[self.tpl.pk]))
        self.assertEqual(r.status_code, 200)
        signers = r.context["initial"]["signers"]
        self.assertEqual([x["id"] for x in signers], [mine.pk])

    def test_admin_save_keeps_existing_other_signer_on_template(self):
        other = self.make_signer("مال همکار", user=self.author)
        tpl = self.make_template(user=self.author, signer=other)
        self.client.force_login(self.admin)
        r = self.client.post(reverse("certs:template_save", args=[tpl.pk]), json.dumps({"elements": tpl.design}), content_type="application/json")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(any(e.get("signer") == other.pk for e in r.json()["elements"]))

    def test_template_ready_drops_excel_boxes_and_marks_ready(self):
        r = self.client.post(reverse("certs:template_ready", args=[self.tpl.pk]))
        self.assertEqual(r.status_code, 302)
        ready = CertTemplate.objects.get(is_ready=True)
        self.assertNotEqual(ready.pk, self.tpl.pk)
        self.assertEqual(ready.background.name != self.tpl.background.name, True)
        ids = {e["id"] for e in ready.design}
        self.assertNotIn("t1", ids)       # {نام} {نام خانوادگی}
        self.assertNotIn("t2", ids)       # {کد پرسنلی}
        self.assertIn("t3", ids)          # فقط {شماره گواهی}
        self.assertIn("q1", ids)
        self.assertEqual(ready.variables, [])
        self.assertFalse(CertTemplate.objects.get(pk=self.tpl.pk).is_ready)

    def test_template_ready_requires_ownership(self):
        self.client.force_login(self.author2)
        self.allow(self.author2)
        self.assertIn(self.client.post(reverse("certs:template_ready", args=[self.tpl.pk])).status_code, (403, 404))
        self.assertFalse(CertTemplate.objects.filter(is_ready=True).exists())

    def test_ready_badge_in_list(self):
        self.client.post(reverse("certs:template_ready", args=[self.tpl.pk]))
        r = self.client.get(reverse("certs:templates"))
        self.assertContains(r, "قالب آماده")

    def test_letter_value_modes(self):
        p = CertProject(title="x", letter_mode="fixed", letter_number="۱۲/۳")
        job = type("J", (), {"letter_mode": "fixed", "letter_number": "۱۲/۳"})()
        row = services.Row(n=1, data={"شماره": "77"}, serial="KH-0001")
        self.assertEqual(services.letter_value(job, row), "۱۲/۳")
        job.letter_mode, job.letter_number = "column", "شماره"
        self.assertEqual(services.letter_value(job, row), "77")
        job.letter_mode = "serial"
        self.assertEqual(services.letter_value(job, row), "KH-0001")
        self.assertEqual(p.letter_mode, "fixed")

    def test_designer_save_persists_letter_and_date_on_project(self):
        job = CertProject.objects.create(title="پروژه", owner=self.author, template=self.tpl, columns=["نام", "شماره"])
        data = {"elements": self.tpl.design, "project": job.pk, "letter": {"mode": "fixed", "value": " ۱۲۳ / ۴۵ "}, "issue_date": "2026-12-01"}
        r = self.client.post(reverse("certs:template_save", args=[self.tpl.pk]), json.dumps(data), content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content)
        job.refresh_from_db()
        self.assertEqual((job.letter_mode, job.letter_number), ("fixed", "۱۲۳ / ۴۵"))
        self.assertEqual(job.issue_date.isoformat(), "2026-12-01")
        data["letter"] = {"mode": "column", "value": "ستون ناموجود"}
        self.client.post(reverse("certs:template_save", args=[self.tpl.pk]), json.dumps(data), content_type="application/json")
        job.refresh_from_db()
        self.assertEqual(job.letter_number, "")        # ستون نامعتبر پذیرفته نمی‌شود

    def test_designer_cannot_write_to_other_users_project(self):
        job = CertProject.objects.create(title="مال دیگری", owner=self.author2, template=self.tpl, columns=["نام"])
        data = {"elements": [], "project": job.pk, "letter": {"mode": "fixed", "value": "999"}, "issue_date": "2026-12-01"}
        self.client.post(reverse("certs:template_save", args=[self.tpl.pk]), json.dumps(data), content_type="application/json")
        job.refresh_from_db()
        self.assertEqual(job.letter_number, "")
        self.assertIsNone(job.issue_date)

    def test_publish_form_has_letter_fields(self):
        from .forms import JobSettingsForm
        f = JobSettingsForm({"title": "t", "issue_date": "2026-12-01", "national_col": "ک", "personnel_col": "",
                             "lookup_mode": "either", "letter_mode": "column", "letter_number": "ستون"}, columns=["ک"])
        self.assertFalse(f.is_valid())
        self.assertIn("letter_number", f.errors)


# ───────────────────────── مهر و نشان به‌عنوان بخش مستقل ─────────────────────────
class StampTests(Base):
    def setUp(self):
        super().setUp()
        self.allow(self.author)
        self.allow(self.author2)
        self.m1 = self.make_stamp("مهر یک", user=self.author)
        self.m2 = self.make_stamp("مهر دو", user=self.author2)
        self.t1 = self.make_template(user=self.author)

    def test_each_user_sees_only_own_stamps_and_admin_sees_all(self):
        self.client.force_login(self.author)
        ids = {m.pk for m in self.client.get(reverse("certs:stamps")).context["stamps"]}
        self.assertEqual(ids, {self.m1.pk})
        self.client.force_login(self.admin)
        ids = {m.pk for m in self.client.get(reverse("certs:stamps")).context["stamps"]}
        self.assertEqual(ids, {self.m1.pk, self.m2.pk})

    def test_cannot_edit_or_delete_foreign_stamp_but_admin_can(self):
        self.client.force_login(self.author)
        self.assertEqual(self.client.get(reverse("certs:stamp_edit", args=[self.m2.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("certs:stamp_delete", args=[self.m2.pk])).status_code, 404)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("certs:stamp_edit", args=[self.m2.pk])).status_code, 200)
        self.assertEqual(self.client.post(reverse("certs:stamp_delete", args=[self.m2.pk])).status_code, 302)
        self.assertFalse(Stamp.objects.filter(pk=self.m2.pk).exists())

    def test_create_stamp_via_form_is_owned_by_creator_and_needs_image(self):
        self.client.force_login(self.author)
        r = self.client.post(reverse("certs:stamp_new"), {"name": "بدون تصویر", "is_active": "on"})
        self.assertEqual(r.status_code, 200)
        f = SimpleUploadedFile("m.png", png_bytes((300, 300), "#ffffff"), content_type="image/png")
        r = self.client.post(reverse("certs:stamp_new"), {"name": "آرم اداره", "is_active": "on", "remove_bg": "on", "image_file": f})
        self.assertEqual(r.status_code, 302, getattr(r, "context", None) and r.context["form"].errors)
        m = Stamp.objects.get(name="آرم اداره")
        self.assertEqual(m.created_by_id, self.author.pk)
        self.assertTrue(m.image.name)

    def test_stamp_tab_exists_and_signer_has_no_stamp_field(self):
        self.client.force_login(self.author)
        self.assertContains(self.client.get(reverse("certs:signers")), "مهر و نشان")
        self.assertNotIn("stamp_file", self.client.get(reverse("certs:signer_new")).context["form"].fields)
        self.assertFalse(hasattr(Signer, "stamp"))

    def test_designer_offers_only_own_stamps(self):
        self.client.force_login(self.author)
        initial = self.client.get(reverse("certs:template_design", args=[self.t1.pk])).context["initial"]
        self.assertEqual({m["id"] for m in initial["stamps"]}, {self.m1.pk})

    def test_cannot_use_foreign_stamp_in_own_template(self):
        self.client.force_login(self.author)
        els = [{"id": "m1", "type": "stamp", "x": .5, "y": .8, "w": .2, "h": .15, "stamp": self.m2.pk}]
        r = self.client.post(reverse("certs:template_save", args=[self.t1.pk]), json.dumps({"elements": els}), content_type="application/json")
        self.assertEqual(r.status_code, 400)
        els[0]["stamp"] = self.m1.pk
        r = self.client.post(reverse("certs:template_save", args=[self.t1.pk]), json.dumps({"elements": els}), content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content)
        self.t1.refresh_from_db()
        self.assertEqual(self.t1.stamp_ids, {self.m1.pk})
        self.assertEqual(self.t1.signer_ids, set())

    def test_stamp_renders_from_stamp_section(self):
        from .fonts import make_resolver

        els, err = design.clean_design([{"type": "stamp", "x": .5, "y": .5, "w": .3, "h": .4, "stamp": self.m1.pk}], family_names(), default_family(), None, {self.m1.pk})
        self.assertIsNone(err)
        bg = Image.new("RGB", (1200, 850), "white")
        blank = rendering.render_certificate(bg, els, {}, make_resolver(), {}, "https://x.ir/v/")
        with_stamp = rendering.render_certificate(bg, els, {}, make_resolver(), {}, "https://x.ir/v/", stamps=services.stamp_assets({self.m1.pk}))
        self.assertNotEqual(blank.tobytes(), with_stamp.tobytes())

    def test_inactive_or_deleted_stamp_blocks_activation(self):
        tpl = self.make_template(user=self.author, stamp=self.m1)
        pk = FlowTests.start(self, tpl=tpl)
        FlowTests.ready(self, pk)
        self.assertEqual(services.Job.load(pk, self.author).blockers(), [])
        Stamp.objects.filter(pk=self.m1.pk).update(is_active=False)
        self.assertTrue(any("مهر" in b for b in services.Job.load(pk, self.author).blockers()))
        Stamp.objects.filter(pk=self.m1.pk).update(is_active=True)
        self.m1.delete()
        self.assertTrue(any("مهر" in b for b in services.Job.load(pk, self.author).blockers()))


class StampMigrationTests(TransactionTestCase):
    """مهر داخل امضاکننده باید به بخش «مهر و نشان» منتقل شود و طرح قالب‌های قبلی خراب نشود."""

    migrate_from = [("certificates", "0005_stamp_serialcounter_letter_fields")]
    migrate_to = [("certificates", "0007_remove_signer_stamp_and_serial_settings")]

    def migrate(self, targets):
        from django.db import connection
        from django.db.migrations.executor import MigrationExecutor

        ex = MigrationExecutor(connection)
        ex.loader.build_graph()
        ex.migrate(targets)
        return ex.loader.project_state(targets).apps

    def tearDown(self):
        from django.db import connection
        from django.db.migrations.executor import MigrationExecutor

        ex = MigrationExecutor(connection)
        ex.loader.build_graph()
        ex.migrate(ex.loader.graph.leaf_nodes())
        super().tearDown()

    def test_stamp_moves_out_of_signer_and_designs_are_rewritten(self):
        old = self.migrate(self.migrate_from)
        from django.contrib.auth import get_user_model

        U = get_user_model()                      # جدول کاربر در دیتابیس به‌روز است؛ فقط اپ گواهی به عقب برگشته
        Signer, Tpl, Proj, Cert, Part = (old.get_model("certificates", n) for n in ("Signer", "CertTemplate", "CertProject", "Certificate", "Participant"))
        user = U.objects.create_user("mig1", password="x")
        with_stamp = Signer.objects.create(name="دکتر الف", title="مدیر", signature="certificates/s1.png", stamp="certificates/stamp1.png", created_by_id=user.pk)
        without = Signer.objects.create(name="دکتر ب", signature="certificates/s2.png", created_by_id=user.pk, is_active=False)
        design = [
            {"id": "a", "type": "signature", "signer": with_stamp.pk, "x": .5, "y": .5, "w": .2, "h": .2},
            {"id": "b", "type": "stamp", "signer": with_stamp.pk, "x": .3, "y": .5, "w": .2, "h": .2},
            {"id": "c", "type": "stamp", "signer": without.pk, "x": .1, "y": .5, "w": .2, "h": .2},
            {"id": "d", "type": "text", "x": .5, "y": .1, "w": .2, "h": .2},
        ]
        tpl = Tpl.objects.create(title="قالب", design=design, width_px=100, height_px=100, created_by_id=user.pk)
        proj = Proj.objects.create(title="پروژه", owner_id=user.pk, template=tpl, letter_mode="fixed", letter_number="556575")
        part = Part.objects.create(project=proj, row_no=1, data={}, name="x", national_key="a", personnel_key="")
        Cert.objects.create(project=proj, participant=part, serial="X-0001")

        new = self.migrate(self.migrate_to)
        Stamp, Tpl2, Cert2, Signer2 = (new.get_model("certificates", n) for n in ("Stamp", "CertTemplate", "Certificate", "Signer"))
        stamps = list(Stamp.objects.all())
        self.assertEqual(len(stamps), 1)                                       # فقط امضاکنندهٔ دارای مهر
        st = stamps[0]
        self.assertEqual((st.image.name, st.is_active, st.created_by_id), ("certificates/stamp1.png", True, user.pk))
        self.assertIn("دکتر الف", st.name)
        d = {e["id"]: e for e in Tpl2.objects.get(pk=tpl.pk).design}
        self.assertEqual(d["b"]["stamp"], st.pk)                                # مهر قالب قدیمی همان تصویر قبلی
        self.assertNotIn("signer", d["b"])
        self.assertIsNone(d["c"]["stamp"])                                      # امضاکنندهٔ بی‌مهر → خالی (مثل قبل چیزی چاپ نمی‌شد)
        self.assertEqual(d["a"]["signer"], with_stamp.pk)                       # عنصر امضا دست نخورد
        self.assertEqual(Cert2.objects.get().letter, "556575")                  # شمارهٔ نامهٔ گواهی قبلی ثبت شد
        self.assertFalse(hasattr(Signer2, "stamp") and "stamp" in [f.name for f in Signer2._meta.get_fields()])


# ───────────────────────── شمارهٔ گواهی خودکار و شمارهٔ نامه (شماره/سریال) ─────────────────────────
class AutoNumberTests(Base):
    start = FlowTests.start
    ready = FlowTests.ready

    def setUp(self):
        super().setUp()
        self.allow(self.author)
        self.tpl = self.make_template(user=self.author)

    def activate(self, **extra):
        pk = self.start()
        self.ready(pk, **extra)
        self.client.post(reverse("certs:project_activate", args=[pk]))
        proj = CertProject.objects.get(pk=pk)
        self.assertEqual(proj.status, "active", services.Job.load(pk, self.author).blockers())
        return proj

    def letters(self, proj):
        return list(proj.certificates.order_by("serial").values_list("letter", flat=True))

    # --- خالص ---
    def test_serial_prefix_comes_from_jalali_year(self):
        import datetime

        self.assertEqual(services.serial_prefix_for(datetime.date(2026, 12, 1)), "CERT-1405-")
        self.assertEqual(services.serial_prefix_for(datetime.date(2025, 12, 1)), "CERT-1404-")
        with override_settings(CERT_SERIAL_PREFIX="KH"):
            self.assertEqual(services.serial_prefix_for(datetime.date(2026, 12, 1)), "KH-1405-")

    def test_letter_text_and_serial_cleaning(self):
        self.assertEqual(services.letter_text("556575"), "556575")
        self.assertEqual(services.letter_text("556575", "21"), "556575/21")
        self.assertEqual(services.letter_text(" 556575 ", ""), "556575")
        self.assertEqual(services.clean_letter_serial("۲۱"), "21")
        self.assertEqual(services.clean_letter_serial("٢١"), "21")
        self.assertEqual(services.clean_letter_serial("2a"), "")
        self.assertEqual(services.clean_letter_serial("1234567890"), "")

    def test_allocate_serials_is_monotonic_and_starts_after_existing(self):
        from django.db import transaction

        proj = CertProject.objects.create(title="p", owner=self.author, template=self.tpl, columns=["نام"])
        part = proj.participants.create(row_no=1, data={}, name="x", national_key="k", personnel_key="")
        Certificate.objects.create(project=proj, participant=part, serial="CERT-1405-0007")   # قدیمیِ دستی
        with transaction.atomic():
            self.assertEqual(services.allocate_serials("CERT-1405-", 2), ["CERT-1405-0008", "CERT-1405-0009"])
            self.assertEqual(services.allocate_serials("CERT-1405-", 1), ["CERT-1405-0010"])
            self.assertEqual(services.allocate_serials("CERT-1406-", 1), ["CERT-1406-0001"])   # سال دیگر از اول
        self.assertEqual(SerialCounter.objects.get(prefix="CERT-1405-").last, 10)

    # --- فعال‌سازی ---
    def test_number_only_prints_that_number_for_everyone(self):
        proj = self.activate(letter_mode="fixed", letter_number="556575")
        self.assertEqual(self.letters(proj), ["556575"] * 3)

    def test_number_and_serial_without_increment(self):
        proj = self.activate(letter_mode="fixed", letter_number="556575", letter_serial="21")
        self.assertEqual(self.letters(proj), ["556575/21"] * 3)
        self.assertFalse(proj.certificates.exclude(letter_seq=None).exists())

    def test_serial_increments_in_order_when_ticked(self):
        proj = self.activate(letter_mode="fixed", letter_number="556575", letter_serial="21", letter_serial_increment="on")
        self.assertEqual(self.letters(proj), ["556575/21", "556575/22", "556575/23"])
        self.assertEqual(list(proj.certificates.order_by("serial").values_list("letter_seq", flat=True)), [21, 22, 23])
        # شمارهٔ ثبت‌شده هنگام ساخت PDF/تصویر هم همان است و با تغییر بعدی تنظیمات عوض نمی‌شود
        CertProject.objects.filter(pk=proj.pk).update(letter_number="999")
        job = services.Job.load(proj.pk, self.author)
        row = services.row_for_participant(proj.participants.get(row_no=2), proj.certificates.get(participant__row_no=2))
        self.assertEqual(services.letter_value(job, row), "556575/22")

    def test_serial_keeps_leading_zeros_width(self):
        proj = self.activate(letter_mode="fixed", letter_number="A", letter_serial="008", letter_serial_increment="on")
        self.assertEqual(self.letters(proj), ["A/008", "A/009", "A/010"])

    def test_reactivation_continues_serial_after_last_used(self):
        rows = [*PEOPLE, ["نو", "نویسنده", 1004, "0013542419"]]
        pk = self.start(rows=rows)
        self.ready(pk, letter_mode="fixed", letter_number="77", letter_serial="21", letter_serial_increment="on")
        services.Job.load(pk, self.author).set_skipped([4], True)    # نفر چهارم فعلاً کنار گذاشته شود
        self.client.post(reverse("certs:project_activate", args=[pk]))
        proj = CertProject.objects.get(pk=pk)
        self.assertEqual(self.letters(proj), ["77/21", "77/22", "77/23"])
        self.client.post(reverse("certs:project_status", args=[pk]), {"action": "deactivate"})
        services.Job.load(pk, self.author).set_skipped([4], False)
        self.client.post(reverse("certs:project_activate", args=[pk]))
        proj.refresh_from_db()
        self.assertEqual(self.letters(proj), ["77/21", "77/22", "77/23", "77/24"])

    def test_column_and_serial_modes_are_saved_at_activation(self):
        rows = [["نام", "نام خانوادگی", "کد پرسنلی", "کد ملی", "ش نامه"], ["علی", "ر", 1, "0499370899", "N-1"], ["مریم", "ا", 2, "0067749828", "N-2"]]
        pk = self.start(rows=rows)
        self.ready(pk, letter_mode="column", letter_number="ش نامه")
        self.client.post(reverse("certs:project_activate", args=[pk]))
        self.assertEqual(self.letters(CertProject.objects.get(pk=pk)), ["N-1", "N-2"])
        proj2 = self.activate(letter_mode="serial")
        self.assertEqual(self.letters(proj2), list(proj2.certificates.order_by("serial").values_list("serial", flat=True)))

    def test_preview_shows_what_activation_will_store(self):
        pk = self.start()
        job = self.ready(pk, letter_mode="fixed", letter_number="5", letter_serial="3", letter_serial_increment="on")
        rows = [r for r in job.rows() if r.included]
        self.assertEqual([r.letter for r in rows], ["5/3", "5/4", "5/5"])
        self.assertEqual([r.serial for r in rows], ["CERT-1405-0001", "CERT-1405-0002", "CERT-1405-0003"])
        self.client.post(reverse("certs:project_activate", args=[pk]))
        after = services.Job.load(pk, self.author)
        self.assertEqual([(r.serial, r.letter) for r in after.rows() if r.included],
                         [(r.serial, r.letter) for r in rows])

    # --- فرم و صفحه ---
    def test_publish_step_has_no_prefix_or_start_and_validates_serial(self):
        pk = self.start()
        r = self.client.get(reverse("certs:step", args=[pk, "publish"]), follow=True)
        self.assertEqual(r.status_code, 200)
        body = r.content.decode()
        self.assertNotIn('name="serial_prefix"', body)
        self.assertNotIn('name="serial_start"', body)
        self.assertIn('name="letter_serial"', body)
        self.assertIn('name="letter_serial_increment"', body)
        r = self.client.post(reverse("certs:project_settings", args=[pk]), {"step": "publish", "title": "t", "issue_date": "2026-12-01",
                                                                           "letter_mode": "fixed", "letter_number": "1", "letter_serial": "ab"})
        proj = CertProject.objects.get(pk=pk)
        self.assertEqual(proj.letter_serial, "")                     # سریال غیرعددی ذخیره نشد

    def test_designer_saves_serial_and_increment_and_preview_uses_them(self):
        self.client.force_login(self.author)
        proj = CertProject.objects.create(title="پروژه", owner=self.author, template=self.tpl, columns=["نام", "شماره"])
        data = {"elements": self.tpl.design, "project": proj.pk, "issue_date": "2026-12-01",
                "letter": {"mode": "fixed", "value": "556575", "serial": "۲۱", "increment": True}}
        r = self.client.post(reverse("certs:template_save", args=[self.tpl.pk]), json.dumps(data), content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content)
        proj.refresh_from_db()
        self.assertEqual((proj.letter_number, proj.letter_serial, proj.letter_serial_increment), ("556575", "21", True))
        data["letter"] = {"mode": "serial", "value": "", "serial": "9", "increment": True}      # در حالت دیگر سریال دست نمی‌خورد
        self.client.post(reverse("certs:template_save", args=[self.tpl.pk]), json.dumps(data), content_type="application/json")
        proj.refresh_from_db()
        self.assertEqual((proj.letter_mode, proj.letter_serial, proj.letter_serial_increment), ("serial", "21", True))
        data["letter"] = {"mode": "fixed", "value": "556575", "serial": "21", "increment": True}
        r = self.client.post(reverse("certs:template_preview", args=[self.tpl.pk]), json.dumps(data), content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content[:200])
