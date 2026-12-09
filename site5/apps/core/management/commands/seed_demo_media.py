"""
عکس، PDF و فیلم نمونه روی داده‌های آزمایشی (فقط توسعه).

    python manage.py seed_demo_data        # اول این (اگر قبلاً اجرا نکرده‌اید)
    python manage.py seed_demo_media       # عکس‌های بهتر + PDF سؤال/راهنما + کلیپ‌های تست
    python manage.py seed_demo_media --clear   # فقط حذف پیوست‌های نمونه (عکس‌های شاخص می‌مانند)

فایل‌ها از پوشهٔ `demo_media/` کنار manage.py خوانده می‌شوند:
    demo_media/images/*.jpg   demo_media/pdf/*.pdf   demo_media/video/*.mp4
هر فایل را با فایل خودتان **هم‌نام** کنید و دوباره اجرا کنید تا همان در سایت بنشیند.
اجرای دوباره تکراری نمی‌سازد؛ پیوست‌های نمونه با عبارت «(نمونه)» در عنوان شناخته می‌شوند.
"""
from pathlib import Path

from django.conf import settings
from django.contrib.contenttypes.models import ContentType
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError

from apps.core.models import Attachment, AttachmentKind, AttachmentRole, Banner
from apps.educational_content.models import EducationalContent
from apps.festivals.models import Festival
from apps.news.models import News
from apps.teacher_resources.models import TeacherResource
from apps.webinars.models import Webinar

MARK = "(نمونه)"
SRC = Path(settings.BASE_DIR) / "demo_media"

# slug (بدون demo-) → تصویر شاخص
COVERS = {
    News: {
        "ai-teachers-course": "news-teacher-ai", "lesson-study-workshops": "news-lesson-study",
        "innovation-festival-call": "news-festival", "senior-math-pack": "news-math-pack",
        "science-lab-reopening": "news-science-lab", "learning-trips-report": "news-trips",
        "digital-safety-guide": "news-digital-safety", "chemistry-meeting": "news-chem-meeting",
    },
    Webinar: {
        "genai-in-class": "web-genai", "skill-based-exams": "web-exams",
        "e-content-tools": "web-econtent", "descriptive-evaluation": "web-evaluation",
    },
    TeacherResource: {
        "active-learning": "res-active", "flipped-classroom": "res-flipped", "digital-citizenship": "res-citizenship",
    },
}

# (مدل، slug، نوع، نقش، عنوان، فایل)
ATTACH = [
    (EducationalContent, "physics-motion-note", "file", AttachmentRole.GENERAL, "نمونه‌سؤال فیزیک دهم", "pdf/physics-grade10-sample.pdf"),
    (EducationalContent, "math7-fractions", "file", AttachmentRole.GENERAL, "نمونه‌سؤال کسر و اعشار هفتم", "pdf/math-grade7-fractions.pdf"),
    (EducationalContent, "math-functions-video", "video", AttachmentRole.GENERAL, "فیلم آموزشی تابع و نمودار", "video/demo-clip-1.mp4"),
    (TeacherResource, "lesson-plan-template", "file", AttachmentRole.FORM, "قالب آمادهٔ طرح درس", "pdf/lesson-plan-template.pdf"),
    (TeacherResource, "screencast-basics", "video", AttachmentRole.GENERAL, "نمونهٔ ضبط صفحهٔ نمایش", "video/demo-clip-1.mp4"),
    (News, "digital-safety-guide", "file", AttachmentRole.GUIDELINE, "راهنمای ایمنی فضای مجازی", "pdf/digital-safety-guide.pdf"),
    (News, "activity-report-circular", "file", AttachmentRole.FORM, "فرم گزارش فعالیت گروه", "pdf/activity-report-form.pdf"),
    (News, "learning-trips-report", "image", AttachmentRole.GALLERY, "گالری ۱", "images/news-lesson-study.jpg"),
    (News, "learning-trips-report", "image", AttachmentRole.GALLERY, "گالری ۲", "images/news-chem-meeting.jpg"),
    (News, "learning-trips-report", "image", AttachmentRole.GALLERY, "گالری ۳", "images/news-math-pack.jpg"),
    (Webinar, "e-content-tools", "video", AttachmentRole.RECORDING, "فیلم ضبط‌شدهٔ وبینار", "video/demo-clip-2.mp4"),
    (Webinar, "descriptive-evaluation", "video", AttachmentRole.RECORDING, "فیلم ضبط‌شدهٔ وبینار", "video/demo-clip-2.mp4"),
    (Festival, "innovation-festival", "file", AttachmentRole.GUIDELINE, "شیوه‌نامهٔ جشنواره", "pdf/activity-report-form.pdf"),
]


class Command(BaseCommand):
    help = "افزودن عکس، PDF و فیلم نمونه به داده‌های آزمایشی (فقط توسعه)"

    def add_arguments(self, parser):
        parser.add_argument("--clear", action="store_true", help="فقط حذف پیوست‌های نمونه")
        parser.add_argument("--force", action="store_true", help="اجرا در محیط غیر DEBUG")

    def handle(self, *args, **opts):
        if not settings.DEBUG and not opts["force"]:
            raise CommandError("این دستور فقط برای توسعه است (DEBUG=False). اگر مطمئنید --force بدهید.")
        if opts["clear"]:
            n, _ = Attachment.objects.filter(title__endswith=MARK).delete()
            self.stdout.write(self.style.SUCCESS(f"{n} پیوست نمونه حذف شد."))
            return
        if not SRC.is_dir():
            raise CommandError(f"پوشهٔ {SRC} پیدا نشد؛ آن را کنار manage.py بگذارید.")
        if not News.objects.filter(slug__startswith="demo-").exists():
            raise CommandError("ابتدا `python manage.py seed_demo_data` را اجرا کنید.")

        covers = attached = 0
        for model, mapping in COVERS.items():
            for slug, img in mapping.items():
                obj = model.objects.filter(slug=f"demo-{slug}").first()
                data = self.read(f"images/{img}.jpg")
                if obj and data:
                    obj.cover_image.save(f"{img}.jpg", ContentFile(data), save=False)
                    obj.cover_alt = obj.title
                    obj.save(update_fields=["cover_image", "cover_alt"])
                    covers += 1
        for i, banner in enumerate(Banner.objects.filter(title__startswith="[نمونه]").order_by("order")[:3], 1):
            data = self.read(f"images/banner-{i}.jpg")
            if data:
                banner.image.save(f"banner-{i}.jpg", ContentFile(data), save=True)
                covers += 1

        for order, (model, slug, kind, role, title, rel) in enumerate(ATTACH):
            obj = model.objects.filter(slug=f"demo-{slug}").first()
            data = self.read(rel)
            if not obj or not data:
                continue
            full_title = f"{title} {MARK}"
            ct = ContentType.objects.get_for_model(model)
            if Attachment.objects.filter(content_type=ct, object_id=obj.pk, title=full_title).exists():
                continue
            att = Attachment(content_object=obj, kind=kind, role=role, title=full_title, order=order)
            att.file.save(Path(rel).name, ContentFile(data), save=False)
            att.full_clean()  # همان اعتبارسنجی پسوند/حجم/محتوای واقعی که فرم‌ها دارند
            att.save()
            attached += 1

        self.stdout.write(self.style.SUCCESS(f"آماده شد: {covers} تصویر، {attached} پیوست تازه (PDF / فیلم / گالری)."))
        self.stdout.write("برای دیدن: /news/ ، /webinars/ ، /teacher-resources/ ، /educational-content/ و صفحهٔ اصلی")

    @staticmethod
    def read(rel):
        p = SRC / rel
        return p.read_bytes() if p.is_file() else None
