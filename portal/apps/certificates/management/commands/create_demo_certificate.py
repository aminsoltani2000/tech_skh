import io
from pathlib import Path

import openpyxl
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from PIL import Image, ImageDraw

from apps.accounts.models import Role, User
from apps.certificates import design
from apps.certificates.fonts import default_family, family_names
from apps.certificates.models import CertKind, CertTemplate


class Command(BaseCommand):
    help = "یک قالب نمونهٔ «تقدیرنامه» با پس‌زمینهٔ ساده و یک فایل اکسل نمونه می‌سازد تا بخش گواهی‌ها را بیازمایید."

    def add_arguments(self, parser):
        parser.add_argument("--xlsx", default="sample_people.xlsx", help="مسیر فایل اکسل نمونه")

    def handle(self, *args, **opts):
        W, H = 3508, 2480
        bg = Image.new("RGB", (W, H), "#fbf8ef")
        d = ImageDraw.Draw(bg)
        d.rectangle([60, 60, W - 60, H - 60], outline="#b08d3c", width=18)
        d.rectangle([110, 110, W - 110, H - 110], outline="#1479a0", width=6)
        buf = io.BytesIO()
        bg.save(buf, "PNG")

        admin = User.objects.filter(role=Role.ADMIN, is_active=True).first()
        els, err = design.clean_design([
            {"id": "title", "type": "text", "x": .5, "y": .15, "w": .7, "h": .12, "size": .085, "bold": True, "font": "Amiri", "color": "#8a6a1f",
             "paras": [{"a": "center", "r": [{"t": "تقدیرنامه"}]}]},
            {"id": "body", "type": "text", "x": .5, "y": .5, "w": .74, "h": .34, "multiline": True, "size": .032, "line_height": 1.9, "align": "justify",
             "paras": [
                 {"a": "center", "r": [{"t": "بسمه تعالی", "b": 1, "f": "Amiri", "s": 1.25}]},
                 {"a": "justify", "r": [{"t": "سلام و عرض احترام؛ بدین‌وسیله از جنابعالی "}, {"t": "{نام} {نام خانوادگی}", "b": 1, "c": "#0b4a63"},
                                       {"t": " با کد پرسنلی "}, {"t": "{کد پرسنلی}", "u": 1}, {"t": " که در برگزاری "},
                                       {"t": "{عنوان گواهی}", "b": 1, "u": 1}, {"t": " نقش‌آفرینی کردید، تقدیر و تشکر می‌شود."}]},
                 {"a": "center", "r": [{"t": "موفق و پیروز باشید", "b": 1}]},
             ]},
            {"id": "num", "type": "text", "x": .2, "y": .93, "w": .28, "h": .04, "size": .024, "align": "right",
             "paras": [{"r": [{"t": "شماره: {شماره گواهی}"}]}]},
            {"id": "date", "type": "text", "x": .2, "y": .88, "w": .28, "h": .04, "size": .024, "align": "right",
             "paras": [{"r": [{"t": "تاریخ: {تاریخ صدور}"}]}]},
            {"id": "qr", "type": "qr", "x": .86, "y": .83, "w": .13, "h": .13 * W / H, "color": "#0b4a63"},
        ], family_names(), default_family(), None)
        if err:
            self.stderr.write(err)
            return
        t = CertTemplate(title="تقدیرنامهٔ نمونه", kind=CertKind.APPRECIATION, width_px=W, height_px=H, design=els, created_by=admin)
        t.background.save("demo.png", ContentFile(buf.getvalue()), save=False)
        t.save()

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "لیست"
        ws.append(["نام", "نام خانوادگی", "کد پرسنلی", "کد ملی"])
        for row in [("علی", "رضایی", 1001, "0499370899"), ("مریم", "احمدی", 1002, "0067749828"), ("حسین", "کریمی‌نژاد", 1003, "0013542419")]:
            ws.append(list(row))
        path = Path(opts["xlsx"]).resolve()
        wb.save(path)
        self.stdout.write(self.style.SUCCESS(f"قالب «{t.title}» ساخته شد (شناسه {t.pk}). اکسل نمونه: {path}"))
        self.stdout.write("برای امضا، از داشبورد ‹ گواهی‌ها ‹ امضاکننده‌ها یک امضا بسازید و در طراح قالب روی گواهی بگذارید.")
