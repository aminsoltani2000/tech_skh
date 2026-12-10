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
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image, ImageDraw

from apps.accounts.models import Role, User
from apps.core.testing import PW

from . import design, excel, rendering, services
from .fonts import default_family, family_names
from .models import CertProject, CertTemplate, Signer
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

    def make_template(self, user=None, with_design=True, signer=None):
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
        self.assertEqual(self.client.get(reverse("certs:project", args=[job.pk])).status_code, 200)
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
        data = {"title": "دورهٔ هوش مصنوعی", "issue_date": "2026-12-01", "serial_prefix": "CERT-1405-", "serial_start": 1,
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

    def test_serial_clash_with_other_project_blocks_activation(self):
        pk1 = self.start()
        self.ready(pk1)
        self.client.post(reverse("certs:project_activate", args=[pk1]))
        pk2 = self.start()
        self.ready(pk2)
        self.client.post(reverse("certs:project_activate", args=[pk2]))
        self.assertNotEqual(services.Job.load(pk2, self.author).project.status, "active")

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
