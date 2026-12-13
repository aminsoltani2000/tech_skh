"""
داده‌های آزمایشی (Demo) برای دیدن صفحهٔ اصلی و بخش‌های سایت. فقط برای توسعه.

    python manage.py seed_demo_data            # ساخت (idempotent؛ چندبار اجرا تکراری نمی‌سازد)
    python manage.py seed_demo_data --reset    # حذف دادهٔ آزمایشی و ساخت دوباره (تاریخ‌ها تازه می‌شود)
    python manage.py seed_demo_data --clear    # فقط حذف دادهٔ آزمایشی

* همهٔ نمونه‌ها اسلاگ `demo-...` دارند (یا در سؤال‌ها منبع «نمونهٔ آزمایشی») و با --clear پاک می‌شوند.
* ۴ کاربر آزمایشی ساخته می‌شود (رمز مشترک: Demo-pass-12345)؛ در محیط غیر DEBUG اجرا نمی‌شود مگر با --force.
* متن‌ها و نام‌ها فرضی‌اند و ربطی به اشخاص/اسناد واقعی ندارند.
"""
import io
import random
from datetime import timedelta

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.core.models import (
    AcademicYear, Attachment, AttachmentKind, AttachmentRole, Banner, BannerPlacement, ChannelType, ContactChannel,
    PublishStatus, RelatedSystem, Tag, Visibility,
)
from apps.curriculum.models import Course, Grade, Stage
from apps.educational_content.models import EducationalContent, ResourceKind
from apps.educational_groups.models import Group, GroupMember, MemberRole
from apps.festivals.models import Festival, FestivalResult, FestivalType
from apps.news.models import News, NewsCategory, NewsPriority
from apps.organizations.models import Organization
from apps.people.models import Person
from apps.question_bank.models import Difficulty, Question, QuestionOption, QuestionType
from apps.reports.models import Report, ReportCategory
from apps.teacher_resources.models import ResourceCategory, ResourceType, TeacherResource
from apps.webinars.models import ExecutionLevel, Webinar, WebinarParticipant

DEMO_PASSWORD = "Demo-pass-12345"
DEMO_NOTE = "نمونهٔ آزمایشی"

PEOPLE = [
    ("مریم", "احمدی", "دبیر ریاضی"), ("علی", "رضایی", "دبیر فیزیک"), ("زهرا", "کریمی", "کارشناس فناوری آموزشی"),
    ("حسین", "موسوی", "دبیر شیمی"), ("فاطمه", "نوری", "دبیر علوم تجربی"), ("رضا", "حسینی", "کارشناس سنجش"),
    ("سارا", "جعفری", "دبیر ادبیات فارسی"), ("محمد", "صادقی", "مدرس هوش مصنوعی"),
]

PARAGRAPHS = [
    "توسعهٔ مهارت‌های دیجیتال معلمان یکی از محورهای اصلی برنامه‌های امسال اداره است. هدف این است که دبیران بتوانند با ابزارهای ساده و در دسترس، تجربهٔ یادگیری کلاس را غنی‌تر کنند.",
    "در این برنامه، نمونه‌های عملی از کلاس‌های واقعی ارائه می‌شود و شرکت‌کنندگان می‌توانند تجربه‌های خود را با همکاران دیگر در استان به اشتراک بگذارند.",
    "فایل‌های تکمیلی، اسلایدها و پیوند ضبط جلسه پس از پایان برنامه در همین پورتال قرار می‌گیرد. برای پرسش‌ها می‌توانید از بخش «ارتباط با ما» استفاده کنید.",
    "گروه‌های آموزشی استان در طول سال تحصیلی گزارش فعالیت‌های خود را ثبت می‌کنند تا نمونه‌های موفق شناسایی و در سطح استان معرفی شوند.",
]


def html(title, extra=""):
    ps = "".join(f"<p>{p}</p>" for p in PARAGRAPHS[:3])
    return f"<h2>{title}</h2>{ps}<ul><li>تاریخ و ساعت در همین صفحه اعلام می‌شود.</li><li>شرکت برای همهٔ همکاران آزاد است.</li></ul>{extra}"


def gradient(seed, size=(1200, 600)):
    """تصویر شاخص آزمایشی: هندسهٔ تخت و ساده با رنگ‌های برند (بدون گرادیان و جلوهٔ تزئینی)."""
    from PIL import Image, ImageDraw

    rnd = random.Random(seed)
    w, h = size
    palette = ["#1f5f7a", "#27665c", "#6b5a3c", "#3a4a63", "#4f6672", "#7a5a26", "#2a4f6e"]
    base = palette[rnd.randrange(len(palette))]

    def shade(hexc, k):
        c = [int(hexc[i:i + 2], 16) for i in (1, 3, 5)]
        return tuple(max(0, min(255, int(v * k))) for v in c)

    img = Image.new("RGB", size, shade(base, 1.0))
    d = ImageDraw.Draw(img)
    x = rnd.randint(int(w * .35), int(w * .65))
    d.polygon([(x, 0), (x + int(w * .28), 0), (x + int(w * .28) - int(h * .6), h), (x - int(h * .6), h)], fill=shade(base, 1.18))
    d.rectangle([0, int(h * .62), w, h], fill=shade(base, .82))
    for k in range(1, 6):
        y = int(h * k / 6)
        d.line([(0, y), (w, y)], fill=shade(base, 1.07), width=1)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=72)
    return ContentFile(buf.getvalue())


def put_image(obj, field, seed, size=(1200, 600)):
    f = getattr(obj, field)
    if not f:
        f.save(f"demo-{seed}.jpg", gradient(seed, size), save=True)


class Command(BaseCommand):
    help = "ساخت داده‌های آزمایشی برای صفحهٔ اصلی و بخش‌های سایت (فقط توسعه)"

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="حذف دادهٔ آزمایشی و ساخت دوباره")
        parser.add_argument("--clear", action="store_true", help="فقط حذف دادهٔ آزمایشی")
        parser.add_argument("--force", action="store_true", help="اجرا در محیط غیر DEBUG")

    def handle(self, *args, **opts):
        if not settings.DEBUG and not opts["force"]:
            raise CommandError("این دستور فقط برای توسعه است (DEBUG=False). اگر مطمئنید --force بدهید.")
        if opts["reset"] or opts["clear"]:
            self.clear()
            if opts["clear"]:
                self.stdout.write(self.style.SUCCESS("دادهٔ آزمایشی حذف شد."))
                return
        call_command("seed_initial_data", verbosity=0)
        with transaction.atomic():
            self.now = timezone.now()
            self.people = self.make_people()
            self.users = self.make_users()
            self.make_group_members()
            self.make_news()
            self.make_webinars()
            self.make_resources()
            self.make_contents()
            self.make_questions()
            self.make_festivals()
            self.make_report()
            self.make_banners_and_systems()
        self.report()

    # ───────────── حذف ─────────────
    def clear(self):
        with transaction.atomic():
            for model in (News, Webinar, TeacherResource, EducationalContent, Festival, Report, Tag, ResourceCategory, ReportCategory):
                model.objects.filter(slug__startswith="demo-").delete()
            Question.objects.filter(source=DEMO_NOTE).delete()
            Banner.objects.filter(title__startswith="[نمونه]").delete()
            RelatedSystem.objects.filter(description__startswith=DEMO_NOTE).delete()
            GroupMember.objects.filter(person__bio=DEMO_NOTE).delete()
            ContactChannel.objects.filter(label=DEMO_NOTE).delete()
            Person.objects.filter(bio=DEMO_NOTE).delete()
            User.objects.filter(username__startswith="demo_").delete()

    # ───────────── افراد و کاربران ─────────────
    def make_people(self):
        out = []
        for first, last, title in PEOPLE:
            p, _ = Person.objects.get_or_create(first_name=first, last_name=last, bio=DEMO_NOTE, defaults={"title": title, "workplace": "آموزش‌وپرورش خراسان جنوبی"})
            out.append(p)
        return out

    def make_users(self):
        users = {}
        content = ["news", "webinars", "teacher-resources", "educational-content", "question-bank", "festivals", "reports"]
        specs = (
            ("admin", Role.ADMIN, "مدیر سایت", []),
            ("author", Role.STAFF, "نویسنده", content),
            ("head", Role.STAFF, "سرگروه فیزیک", content + ["educational-groups"]),
            ("viewer", Role.VIEWER, "", []),
        )
        for name, role, title, perms in specs:
            u, created = User.objects.get_or_create(
                username=f"demo_{name}",
                defaults={"role": role, "first_name": "آزمایشی", "last_name": name, "title": title, "module_perms": perms},
            )
            if created:
                u.set_password(DEMO_PASSWORD)
                u.save()
            users[name] = u
        # سرگروه فیزیک و ریاضی متوسطه دوم = پروفایل «علی رضایی» وصل به demo_head
        head_person = self.people[1]
        if head_person.user_id != users["head"].pk:
            head_person.user = users["head"]
            head_person.save(update_fields=["user"])
        return users

    def make_group_members(self):
        plan = {"senior-high-physics": (1, [2, 3]), "senior-high-mathematics": (0, [4, 5]), "junior-high-mathematics": (0, [6])}
        for slug, (head_i, member_is) in plan.items():
            group = Group.objects.filter(slug=slug).first()
            if not group:
                continue
            GroupMember.objects.get_or_create(group=group, person=self.people[head_i], defaults={"role": MemberRole.HEAD, "order": 0})
            for k, i in enumerate(member_is, 1):
                GroupMember.objects.get_or_create(group=group, person=self.people[i], defaults={"role": MemberRole.MEMBER, "order": k})
            for kind, url in ((ChannelType.SHAD, "https://example.com/shad-demo"), (ChannelType.EITAA, "https://example.com/eitaa-demo")):
                ContactChannel.objects.get_or_create(
                    content_type=__import__("django.contrib.contenttypes.models", fromlist=["ContentType"]).ContentType.objects.get_for_model(Group),
                    object_id=group.pk, channel_type=kind, defaults={"value": url, "label": DEMO_NOTE},
                )

    # ───────────── کمکی ─────────────
    def groups(self, *slugs):
        return list(Group.objects.filter(slug__in=slugs))

    def orgs(self, *slugs):
        return list(Organization.objects.filter(slug__in=slugs))

    def tag(self, name):
        return Tag.objects.get_or_create(slug=f"demo-{name}", defaults={"name": f"آزمایشی-{name}"})[0]

    def base(self, days_ago, hours=0):
        return {"status": PublishStatus.PUBLISHED, "published_at": self.now - timedelta(days=days_ago, hours=hours),
                "created_by": self.users["admin"], "updated_by": self.users["admin"]}

    # ───────────── اخبار ─────────────
    def make_news(self):
        P = NewsPriority
        items = [
            ("ai-teachers-course", "آغاز ثبت‌نام دورهٔ آموزشی هوش مصنوعی برای دبیران", "announcements", P.IMPORTANT, True, False, 1, ["senior-high-physics"], ["artificial-intelligence"]),
            ("lesson-study-workshops", "برگزاری کارگاه‌های درس‌پژوهی در شهرستان‌های استان", "educational-news", P.NORMAL, True, False, 2, ["junior-high-lesson-study"], ["lesson-study"]),
            ("innovation-festival-call", "فراخوان شرکت در جشنوارهٔ فناوری و نوآوری آموزشی", "calls", P.URGENT, True, True, 3, [], ["professional-development"]),
            ("senior-math-pack", "انتشار بستهٔ آموزشی ریاضی متوسطه دوم", "educational-news", P.NORMAL, True, False, 4, ["senior-high-mathematics"], []),
            ("activity-report-circular", "بخشنامهٔ ثبت گزارش فعالیت گروه‌های آموزشی", "circulars", P.IMPORTANT, False, False, 5, [], []),
            ("learning-trips-report", "گزارش تصویری از همایش سفریادگیری دانش‌آموزان", "event-reports", P.NORMAL, False, False, 6, [], ["learning-trips"]),
            ("chemistry-meeting", "نشست هم‌اندیشی دبیران شیمی با دبیرخانهٔ کشوری", "secretariat-news", P.NORMAL, False, False, 7, [], ["chemistry"]),
            ("online-exam-tools", "معرفی ابزارهای رایگان طراحی آزمون آنلاین", "educational-news", P.NORMAL, False, False, 8, ["senior-high-physics"], []),
            ("teaching-patterns-results", "اعلام نتایج جشنوارهٔ الگوهای برتر تدریس", "festival-news", P.IMPORTANT, False, False, 10, [], ["lesson-study"]),
            ("physics-group-plan", "برنامهٔ گروه فیزیک برای نیم‌سال دوم", "group-news", P.NORMAL, False, False, 12, ["senior-high-physics"], []),
            ("question-bank-guide", "راهنمای استفاده از بانک سؤالات پورتال", "announcements", P.NORMAL, False, False, 14, [], []),
            ("weekly-calendar", "تقویم آموزشی و رویدادهای هفتهٔ آینده", "announcements", P.NORMAL, False, False, 15, [], []),
            ("digital-safety-guide", "راهنمای ایمنی فضای مجازی برای دانش‌آموزان", "educational-news", P.NORMAL, False, False, 16, [], []),
            ("science-lab-reopening", "آغاز به‌کار آزمایشگاه‌های علوم مدارس منتخب", "group-news", P.NORMAL, False, False, 18, ["junior-high-science"], []),
        ]
        for i, (slug, title, cat, priority, featured, pinned, days, groups, orgs) in enumerate(items):
            n, created = News.objects.get_or_create(
                slug=f"demo-{slug}",
                defaults={"title": title, "summary": PARAGRAPHS[i % 4][:150], "body": html(title), "priority": priority,
                          "category": NewsCategory.objects.filter(slug=cat).first(), "is_featured": featured,
                          "is_pinned": pinned, "author": self.people[2 + i % 3], **self.base(days)},
            )
            if created:
                n.groups.set(self.groups(*groups))
                n.organizations.set(self.orgs(*orgs))
                n.tags.set([self.tag("آموزش"), self.tag("فناوری")][: 1 + i % 2])
                if i % 2 == 0:
                    Attachment.objects.create(content_object=n, kind=AttachmentKind.LINK, role=AttachmentRole.SOURCE,
                                              title="منبع مرتبط (نمونه)", external_url="https://example.com/source")
            put_image(n, "cover_image", f"news{i}")

    # ───────────── وبینارها ─────────────
    def make_webinars(self):
        now = self.now
        items = [  # slug, title, start_delta(h), duration(h), level, canceled
            ("genai-in-class", "آشنایی با هوش مصنوعی مولد در کلاس درس", 48, 2, ExecutionLevel.PROVINCIAL, False),
            ("skill-based-exams", "طراحی آزمون مهارت‌محور", 24 * 5, 2, ExecutionLevel.PROVINCIAL, False),
            ("lesson-study-step", "درس‌پژوهی گام‌به‌گام", 24 * 9, 2, ExecutionLevel.NATIONAL, False),
            ("e-content-tools", "ساخت محتوای الکترونیکی با ابزارهای رایگان", -0.5, 1.5, ExecutionLevel.PROVINCIAL, False),
            ("descriptive-evaluation", "ارزشیابی توصیفی در متوسطه اول", -24 * 6, 2, ExecutionLevel.DISTRICT, False),
            ("teacher-collab", "همکاری و یادگیری حرفه‌ای معلمان", -24 * 15, 2, ExecutionLevel.PROVINCIAL, False),
            ("physics-lab-cancelled", "آزمایشگاه مجازی فیزیک (لغو شد)", 24 * 12, 2, ExecutionLevel.PROVINCIAL, True),
        ]
        stage = Stage.objects.filter(slug="senior-high").first()
        for i, (slug, title, start_h, dur, level, canceled) in enumerate(items):
            start = now + timedelta(hours=start_h)
            w, created = Webinar.objects.get_or_create(
                slug=f"demo-{slug}",
                defaults={"title": title, "summary": PARAGRAPHS[i % 4][:150], "body": html(title), "starts_at": start,
                          "ends_at": start + timedelta(hours=dur), "execution_level": level, "is_canceled": canceled,
                          "cancel_reason": "به دلیل تداخل زمانی برگزار نمی‌شود." if canceled else "",
                          "audience": "دبیران متوسطه دوم", "registration_url": "https://example.com/register-demo",
                          "author": self.people[7], **self.base(max(1, i))},
            )
            if created:
                w.stages.set([stage] if stage else [])
                WebinarParticipant.objects.create(webinar=w, person=self.people[7 - i % 2], role="instructor")
                WebinarParticipant.objects.create(webinar=w, person=self.people[2], role="host", order=1)
                w.groups.set(self.groups("senior-high-physics")[:1] if i % 2 == 0 else [])
            put_image(w, "cover_image", f"web{i}", (900, 600))

    # ───────────── آموزش معلمان ─────────────
    def make_resources(self):
        cats = {}
        for slug, name in (("demo-articles", "مقالات"), ("demo-guides", "درسنامه و راهنما"), ("demo-videos", "فیلم‌های آموزشی")):
            cats[slug] = ResourceCategory.objects.get_or_create(slug=slug, defaults={"name": f"{name} (آزمایشی)"})[0]
        items = [
            ("active-learning", "یادگیری فعال در کلاس‌های پرجمعیت", "demo-articles", ResourceType.ARTICLE),
            ("flipped-classroom", "راهنمای گام‌به‌گام کلاس معکوس", "demo-guides", ResourceType.LESSON_NOTE),
            ("screencast-basics", "ضبط صفحهٔ نمایش برای تدریس", "demo-videos", ResourceType.VIDEO),
            ("formative-assessment", "ارزشیابی تکوینی با ابزارهای ساده", "demo-articles", ResourceType.ARTICLE),
            ("digital-citizenship", "شهروندی دیجیتال برای دانش‌آموزان", "demo-guides", ResourceType.PRESENTATION),
            ("lesson-plan-template", "قالب آمادهٔ طرح درس", "demo-guides", ResourceType.FILE),
        ]
        stage = Stage.objects.filter(slug="senior-high").first()
        for i, (slug, title, cat, rtype) in enumerate(items):
            r, created = TeacherResource.objects.get_or_create(
                slug=f"demo-{slug}",
                defaults={"title": title, "summary": PARAGRAPHS[(i + 1) % 4][:150], "body": html(title), "category": cats[cat],
                          "resource_type": rtype, "author": self.people[2 + i % 4], **self.base(i + 1)},
            )
            if created:
                r.stages.set([stage] if stage else [])
            put_image(r, "cover_image", f"res{i}", (900, 600))

    # ───────────── محتوای آموزشی درسی ─────────────
    def make_contents(self):
        def course(stage, slug):
            return Course.objects.filter(stage__slug=stage, slug=slug).select_related("stage").first()

        items = [
            ("physics-motion-note", "جزوهٔ حرکت‌شناسی (فیزیک ۱)", ("senior-high", "physics"), "grade-10", ResourceKind.NOTE),
            ("physics-electric-lesson", "درسنامهٔ الکتریسیتهٔ ساکن", ("senior-high", "physics"), "grade-11", ResourceKind.LESSON),
            ("math-functions-video", "فیلم آموزشی تابع و نمودار", ("senior-high", "theoretical-mathematics"), "grade-10", ResourceKind.VIDEO),
            ("math7-fractions", "نمونه‌سؤال کسر و اعشار هفتم", ("junior-high", "mathematics"), "grade-7", ResourceKind.SAMPLE_QUESTIONS),
            ("biology-cell-infographic", "اینفوگرافیک ساختار سلول", ("senior-high", "biology"), "grade-10", ResourceKind.INFOGRAPHIC),
            ("persian-writing-note", "جزوهٔ نگارش و ویرایش", ("senior-high", "persian-literature"), "grade-11", ResourceKind.NOTE),
        ]
        for i, (slug, title, (st, cs), grade_slug, kind) in enumerate(items):
            c = course(st, cs)
            if not c:
                continue
            grade = Grade.objects.filter(stage=c.stage, slug=grade_slug).first()
            obj, created = EducationalContent.objects.get_or_create(
                slug=f"demo-{slug}",
                defaults={"title": title, "summary": PARAGRAPHS[i % 4][:150], "body": html(title), "course": c, "grade": grade,
                          "resource_kind": kind, "author": self.people[1 + i % 5], **self.base(i + 1)},
            )
            if created:
                obj.groups.set(self.groups(f"{st}-{cs}"))
            if i < 3:
                put_image(obj, "cover_image", f"cnt{i}", (900, 600))

    # ───────────── بانک سؤال ─────────────
    def make_questions(self):
        if Question.objects.filter(source=DEMO_NOTE).exists():
            return
        physics = Course.objects.filter(stage__slug="senior-high", slug="physics").first()
        math = Course.objects.filter(stage__slug="junior-high", slug="mathematics").first()
        grade10 = Grade.objects.filter(stage__slug="senior-high", slug="grade-10").first()
        grade7 = Grade.objects.filter(stage__slug="junior-high", slug="grade-7").first()
        specs = [
            (physics, grade10, "جسمی با سرعت ثابت ۲۰ متر بر ثانیه حرکت می‌کند. در ۵ ثانیه چند متر جابه‌جا می‌شود؟", Difficulty.EASY,
             ["۴ متر", "۲۵ متر", "۱۰۰ متر", "۱۰ متر"], 2, "جابه‌جایی برابر است با سرعت × زمان = ۲۰ × ۵ = ۱۰۰ متر."),
            (physics, grade10, "کدام کمیت برداری است؟", Difficulty.EASY, ["جرم", "سرعت", "تندی", "زمان"], 1, "سرعت هم اندازه دارد هم جهت."),
            (physics, grade10, "واحد نیرو در SI کدام است؟", Difficulty.EASY, ["ژول", "وات", "نیوتن", "پاسکال"], 2, "نیرو با نیوتن سنجیده می‌شود."),
            (math, grade7, "حاصل ۱/۲ + ۱/۴ کدام است؟", Difficulty.MEDIUM, ["۱/۶", "۳/۴", "۲/۶", "۱/۸"], 1, "۱/۲ = ۲/۴ پس مجموع ۳/۴ می‌شود."),
            (math, grade7, "بزرگ‌ترین عدد کدام است؟", Difficulty.EASY, ["۰٫۵", "۰٫۰۵", "۰٫۵۵", "۰٫۰۵۵"], 2, "۰٫۵۵ از بقیه بزرگ‌تر است."),
        ]
        for i, (course, grade, text, diff, options, correct, answer) in enumerate(specs):
            if not course:
                continue
            q = Question.objects.create(
                title=f"نمونه سؤال {course.name} {grade.name} — {i + 1}", summary=text[:120], text=f"<p>{text}</p>", question_type=QuestionType.MULTIPLE_CHOICE, difficulty=diff, course=course, grade=grade,
                answer=f"<p>{answer}</p>", source=DEMO_NOTE, author=self.people[1], score="1", estimated_minutes=2,
                **self.base(i + 1),
            )
            for k, opt in enumerate(options):
                QuestionOption.objects.create(question=q, text=opt, is_correct=(k == correct), order=k)

    # ───────────── جشنواره‌ها ─────────────
    def make_festivals(self):
        today = timezone.localdate()
        year = AcademicYear.objects.filter(is_current=True).first()
        items = [
            ("innovation-festival", "جشنوارهٔ فناوری و نوآوری آموزشی", FestivalType.FESTIVAL, -10, 30, False),
            ("teaching-patterns", "جشنوارهٔ الگوهای برتر تدریس", FestivalType.FESTIVAL, -60, -20, True),
            ("digital-content-call", "فراخوان تولید محتوای دیجیتال", FestivalType.CALL, 15, 60, False),
        ]
        for i, (slug, title, ftype, start_d, deadline_d, with_results) in enumerate(items):
            f, created = Festival.objects.get_or_create(
                slug=f"demo-{slug}",
                defaults={"title": title, "summary": PARAGRAPHS[i % 4][:150], "body": html(title), "festival_type": ftype,
                          "academic_year": year, "organizer": "اداره فناوری آموزشی خراسان جنوبی",
                          "audience": "دبیران و دانش‌آموزان", "starts_on": today + timedelta(days=start_d),
                          "submission_deadline": today + timedelta(days=deadline_d),
                          "registration_url": "https://example.com/festival-demo", **self.base(i + 3)},
            )
            if created and with_results:
                FestivalResult.objects.create(festival=f, title="فهرست برگزیدگان (نمونه)", body="<p>نتایج آزمایشی برای نمایش.</p>",
                                              is_published=True, published_at=self.now)
            if i < 2:
                put_image(f, "cover_image", f"fest{i}", (900, 600))

    # ───────────── گزارش (فقط اعضا) ─────────────
    def make_report(self):
        cat = ReportCategory.objects.get_or_create(slug="demo-lesson-study", defaults={"name": "گزارش درس‌پژوهی (آزمایشی)"})[0]
        Report.objects.get_or_create(
            slug="demo-lesson-study-report",
            defaults={"title": "گزارش نمونهٔ درس‌پژوهی گروه فیزیک", "summary": "این گزارش فقط برای کاربران واردشده دیده می‌شود.",
                      "body": html("گزارش نمونه"), "category": cat, "academic_year": AcademicYear.objects.filter(is_current=True).first(),
                      "report_date": timezone.localdate(), "visibility": Visibility.MEMBERS, **self.base(2)},
        )

    # ───────────── بنرها و سامانه‌ها ─────────────
    def make_banners_and_systems(self):
        banners = [
            ("[نمونه] خوش آمدید به پورتال", "اخبار، آموزش و گروه‌های آموزشی استان در یک‌جا", "/news/", "مشاهدهٔ اخبار"),
            ("[نمونه] ثبت‌نام دورهٔ هوش مصنوعی", "ویژهٔ دبیران متوسطه اول و دوم", "/webinars/", "وبینارها"),
            ("[نمونه] بانک سؤالات پورتال", "سؤال‌های طبقه‌بندی‌شده بر اساس درس و پایه", "/question-bank/", "ورود به بانک"),
        ]
        for i, (title, sub, link, btn) in enumerate(banners):
            b, _ = Banner.objects.get_or_create(
                title=title, defaults={"placement": BannerPlacement.HOME_HERO, "subtitle": sub, "link_url": link,
                                       "button_text": btn, "order": i, "alt_text": title},
            )
            put_image(b, "image", f"banner{i}", (1400, 450))
        systems = [
            ("سامانهٔ ارزیابی دبیران", "https://example.com/teacher-evaluation"), ("سامانهٔ پایش عملکرد", "https://example.com/monitoring"),
            ("سامانهٔ ثبت گزارش‌ها", "https://example.com/reports"), ("سامانهٔ ثبت فعالیت گروه‌ها", "https://example.com/activities"),
            ("شبکهٔ ملی مدارس (شاد)", "https://example.com/shad"),
        ]
        for i, (title, url) in enumerate(systems):
            RelatedSystem.objects.get_or_create(title=title, defaults={"url": url, "order": i, "description": f"{DEMO_NOTE}؛ لینک نمونه"})

    def report(self):
        out = self.stdout.write
        out(self.style.SUCCESS("داده‌های آزمایشی آماده شد."))
        out(f"  اخبار: {News.objects.filter(slug__startswith='demo-').count()} | وبینار: {Webinar.objects.filter(slug__startswith='demo-').count()} | "
            f"منابع معلمان: {TeacherResource.objects.filter(slug__startswith='demo-').count()} | "
            f"محتوای درسی: {EducationalContent.objects.filter(slug__startswith='demo-').count()} | "
            f"سؤال: {Question.objects.filter(source=DEMO_NOTE).count()} | جشنواره: {Festival.objects.filter(slug__startswith='demo-').count()}")
        out(f"  کاربران آزمایشی (رمز همه: {DEMO_PASSWORD}): demo_admin ، demo_author ، demo_head ، demo_viewer")
