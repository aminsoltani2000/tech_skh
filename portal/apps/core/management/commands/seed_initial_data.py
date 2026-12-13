"""
داده‌های اولیهٔ ساختاری (مقاطع، پایه‌ها، دروس/گروه‌ها، دبیرخانه‌ها، دسته‌های خبر، منوها) بر اساس سند Tech-Teo.
idempotent است: چندبار اجرا شود، تکراری نمی‌سازد.   python manage.py seed_initial_data
فهرست دروس از روی سند تهران است؛ پیش از انتشار باید با فهرست واقعی خراسان جنوبی تطبیق داده شود.
"""
from django.core.management.base import BaseCommand
from django.db import transaction

from apps.core.models import AcademicYear, Menu, MenuItem, PublishStatus, StaticPage
from apps.curriculum.models import Course, Grade, Stage, StudyField
from apps.educational_groups.models import Group
from apps.news.models import NewsCategory
from apps.organizations.models import Organization, OrganizationKind

STAGES = {
    "ابتدایی": {
        "grades": ["اول", "دوم", "سوم", "چهارم", "پنجم", "ششم"],
        "courses": [
            "فارسی", "ریاضی", "علوم تجربی", "مطالعات اجتماعی", "هدیه‌های آسمانی", "قرآن", "هنر", "کار و فناوری",
            "تربیت بدنی",
        ],
    },
    "متوسطه اول": {
        "grades": ["هفتم", "هشتم", "نهم"],
        "courses": [
            "ادبیات فارسی", "آمادگی دفاعی", "درس‌پژوهی", "ریاضی", "زبان انگلیسی", "سنجش", "عربی",
            "علوم تجربی", "فرهنگ و هنر", "قرآن", "مطالعات اجتماعی", "هوش مصنوعی", "کار و فناوری", "پیام آسمانی",
        ],
    },
    "متوسطه دوم": {
        "grades": ["دهم", "یازدهم", "دوازدهم"],
        "courses": [
            "ریاضی نظری", "آزمایشگاه علوم", "آمادگی دفاعی", "ادبیات فارسی", "اقتصاد", "تاریخ", "جغرافیا",
            "دین و زندگی", "روان‌شناسی", "زبان انگلیسی", "زمین‌شناسی", "زیست‌شناسی", "عربی", "علوم اجتماعی",
            "فلسفه و منطق", "فیزیک", "معارف اسلامی",
        ],
    },
    "هنرستان": {
        "grades": ["دهم", "یازدهم", "دوازدهم"],
        "courses": [
            "تربیت بدنی", "هنرهای تجسمی", "الکتروتکنیک", "الکترونیک", "امور باغی و زراعی", "امور دامی",
            "تأسیسات مکانیکی", "تغذیه و سفر", "حسابداری", "شایستگی‌های غیرفنی", "صنایع دستی", "هنرهای نمایشی",
            "کامپیوتر", "گرافیک",
        ],
    },
}
# اسلاگ‌های انگلیسی معنادار (استاندارد URL پروژه)؛ هر چیز غایب از این جدول‌ها آوانگاری می‌شود.
# اسلاگ «هنرستان» عمداً همان technical-vocational مانده تا آدرس‌ها و لینک‌های قبلی نشکنند.
STAGE_SLUGS = {
    "ابتدایی": "primary", "متوسطه اول": "junior-high", "متوسطه دوم": "senior-high", "هنرستان": "technical-vocational",
}
COURSE_SLUGS = {
    "ادبیات فارسی": "persian-literature", "آمادگی دفاعی": "defense-readiness", "درس‌پژوهی": "lesson-study",
    "ریاضی": "mathematics", "زبان انگلیسی": "english", "سنجش": "assessment", "عربی": "arabic", "علوم تجربی": "science",
    "فرهنگ و هنر": "culture-and-art", "قرآن": "quran", "مطالعات اجتماعی": "social-studies", "هوش مصنوعی": "artificial-intelligence",
    "کار و فناوری": "work-and-technology", "پیام آسمانی": "heavenly-message", "ریاضی نظری": "theoretical-mathematics",
    "آزمایشگاه علوم": "science-lab", "اقتصاد": "economics", "تاریخ": "history", "جغرافیا": "geography",
    "دین و زندگی": "religion-and-life", "روان‌شناسی": "psychology", "زمین‌شناسی": "geology", "زیست‌شناسی": "biology",
    "علوم اجتماعی": "sociology", "فلسفه و منطق": "philosophy-and-logic", "فیزیک": "physics", "معارف اسلامی": "islamic-studies",
    "تربیت بدنی": "physical-education", "هنرهای تجسمی": "visual-arts", "الکتروتکنیک": "electrotechnics",
    "الکترونیک": "electronics", "امور باغی و زراعی": "horticulture-and-agriculture", "امور دامی": "animal-husbandry",
    "تأسیسات مکانیکی": "mechanical-installations", "تغذیه و سفر": "nutrition-and-hospitality", "حسابداری": "accounting",
    "شایستگی‌های غیرفنی": "non-technical-skills", "صنایع دستی": "handicrafts", "هنرهای نمایشی": "performing-arts",
    "کامپیوتر": "computer", "گرافیک": "graphic-design",
    "فارسی": "persian", "هدیه‌های آسمانی": "heavenly-gifts", "هنر": "art",
}
GRADE_SLUGS = {
    "اول": "grade-1", "دوم": "grade-2", "سوم": "grade-3", "چهارم": "grade-4", "پنجم": "grade-5", "ششم": "grade-6",
    "هفتم": "grade-7", "هشتم": "grade-8", "نهم": "grade-9", "دهم": "grade-10", "یازدهم": "grade-11", "دوازدهم": "grade-12"}
FIELD_SLUGS = ["math-physics", "experimental-sciences", "islamic-studies", "humanities", "technical-branch", "vocational-branch"]
ORG_SLUGS = {
    "شیمی": "chemistry", "مکانیک خودرو": "auto-mechanics", "هنرهای نمایشی": "performing-arts",
    "توسعه حرفه‌ای": "professional-development", "درس‌پژوهی": "lesson-study", "سفریادگیری": "learning-trips",
    "هوش مصنوعی": "artificial-intelligence",
}
NEWS_CATEGORY_SLUGS = ["announcements", "educational-news", "calls", "circulars", "event-reports", "group-news", "secretariat-news", "festival-news"]
FIELDS = ["ریاضی و فیزیک", "علوم تجربی", "علوم و معارف اسلامی", "ادبیات و علوم انسانی", "شاخهٔ فنی‌وحرفه‌ای", "شاخهٔ کاردانش"]
SECRETARIATS = ["شیمی", "مکانیک خودرو", "هنرهای نمایشی"]
QUALITY_GROUPS = ["توسعه حرفه‌ای", "درس‌پژوهی", "سفریادگیری", "هوش مصنوعی"]
NEWS_CATEGORIES = ["اطلاعیه", "خبر آموزشی", "فراخوان", "بخشنامه", "گزارش رویداد", "اخبار گروه‌های درسی", "اخبار دبیرخانه‌ها", "اخبار جشنواره‌ها"]
MAIN_MENU = [
    # (عنوان، نشانی، زیرمنوها) — «درباره ما» و «ارتباط با ما» در پابرگ هستند، نه منوی بالا
    ("صفحه اصلی", "/", ()), ("اخبار و رویدادها", "/news/", ()), ("آموزش معلمان", "/teacher-resources/", ()),
    ("دبیرخانه‌ها و گروه‌ها", "/organizations/", ()),
    ("بانک سوال و محتوا", "#", (("بانک سؤالات", "/question-bank/"), ("محتوای آموزشی", "/educational-content/"))),
    ("جشنواره‌ها و فراخوان‌ها", "/festivals/", ()), ("دریافت گواهی", "/certificates/my/", ()),
]

ABOUT_BODY = """
<h2>مأموریت ما</h2>
<p>این پورتال، درگاه رسمی اطلاع‌رسانی و ارتباط اداره فناوری و گروه‌های آموزشی آموزش‌وپرورش خراسان جنوبی است. هدف ما فراهم‌کردن دسترسی ساده و سریع معلمان، سرگروه‌ها و دانش‌آموزان استان به اخبار، محتوای آموزشی، وبینارها و سامانه‌های مرتبط است.</p>
<h2>آنچه در پورتال می‌یابید</h2>
<ul>
<li>اخبار، اطلاعیه‌ها و فراخوان‌های اداره و گروه‌های آموزشی</li>
<li>محتوای توسعهٔ حرفه‌ای معلمان و وبینارهای زنده و ضبط‌شده</li>
<li>صفحهٔ اختصاصی هر گروه درسی، دبیرخانه و گروه کیفیت‌بخشی</li>
<li>بانک محتوای آموزشی و بانک سؤالات طبقه‌بندی‌شده</li>
</ul>
<h2>رویکرد ما</h2>
<p>هر محتوا یک‌بار ثبت می‌شود و در بخش‌های مرتبط نمایش داده می‌شود؛ تا اطلاعات دقیق، به‌روز و قابل پیگیری بماند. نظرات و پیشنهادهای شما را از طریق صفحهٔ «ارتباط با ما» می‌شنویم.</p>
"""


class Command(BaseCommand):
    help = "ساخت داده‌های ساختاری اولیه (idempotent)"

    @transaction.atomic
    def handle(self, *args, **options):
        for i, name in enumerate(FIELDS):
            StudyField.objects.get_or_create(name=name, defaults={"order": i, "slug": FIELD_SLUGS[i]})

        for si, (stage_name, data) in enumerate(STAGES.items()):
            stage, _ = Stage.objects.get_or_create(
                name=stage_name, defaults={"order": si, "slug": STAGE_SLUGS[stage_name]}
            )
            for gi, g in enumerate(data["grades"]):
                Grade.objects.get_or_create(stage=stage, name=g, defaults={"order": gi, "slug": GRADE_SLUGS[g]})
            for ci, c in enumerate(data["courses"]):
                cslug = COURSE_SLUGS[c]
                course, _ = Course.objects.get_or_create(stage=stage, name=c, defaults={"order": ci, "slug": cslug})
                Group.objects.get_or_create(
                    stage=stage, name=c,
                    defaults={"course": course, "order": ci, "status": PublishStatus.PUBLISHED,
                              "slug": f"{stage.slug}-{cslug}"},
                )

        for i, name in enumerate(SECRETARIATS):
            Organization.objects.get_or_create(
                kind=OrganizationKind.SECRETARIAT, name=name,
                defaults={"order": i, "status": PublishStatus.PUBLISHED, "slug": ORG_SLUGS[name]},
            )
        for i, name in enumerate(QUALITY_GROUPS):
            Organization.objects.get_or_create(
                kind=OrganizationKind.QUALITY_GROUP, name=name,
                defaults={"order": i, "status": PublishStatus.PUBLISHED, "slug": ORG_SLUGS[name]},
            )

        for i, name in enumerate(NEWS_CATEGORIES):
            NewsCategory.objects.get_or_create(name=name, defaults={"order": i, "slug": NEWS_CATEGORY_SLUGS[i]})

        menu, _ = Menu.objects.get_or_create(key="main", defaults={"name": "منوی اصلی"})
        for i, (title, url, kids) in enumerate(MAIN_MENU):
            parent, _ = MenuItem.objects.get_or_create(
                menu=menu, parent=None, title=title, defaults={"url": url, "order": i})
            for ki, (ktitle, kurl) in enumerate(kids):
                MenuItem.objects.get_or_create(
                    menu=menu, parent=parent, title=ktitle, defaults={"url": kurl, "order": ki})
        # زیرمنوی «آموزش معلمان»: مقاطع، و بعد از یک خط جداکننده «وبینارها» (با هاور روی منو باز می‌شود)
        teachers = MenuItem.objects.filter(menu=menu, title="آموزش معلمان", parent__isnull=True).first()
        if teachers:
            si = -1
            for si, stage in enumerate(Stage.objects.filter(is_active=True).order_by("order", "name")):
                MenuItem.objects.get_or_create(
                    menu=menu, parent=teachers, title=stage.name,
                    defaults={"url": f"{teachers.url}?stage={stage.slug}", "order": si})
            MenuItem.objects.get_or_create(
                menu=menu, parent=teachers, title="وبینارها",
                defaults={"url": "/webinars/", "order": si + 1, "separator_before": si >= 0})

        AcademicYear.objects.get_or_create(start_year=1405, defaults={"is_current": True})

        StaticPage.objects.get_or_create(
            slug="about",
            defaults={
                "title": "درباره ما",
                "lead": "پورتال رسمی اداره فناوری و گروه‌های آموزشی آموزش‌وپرورش خراسان جنوبی؛ اطلاع‌رسانی، آموزش و ارتباط در یک‌جا.",
                "body": ABOUT_BODY, "status": PublishStatus.PUBLISHED,
            },
        )
        self.stdout.write(self.style.SUCCESS("داده‌های اولیه ساخته شد."))
