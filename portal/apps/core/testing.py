"""ابزار مشترک تست‌ها (Factoryهای سبک)."""
from datetime import timedelta

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.core.models import AcademicYear, Attachment, AttachmentKind, PublishStatus, Tag, Visibility
from apps.curriculum.models import Chapter, Course, Grade, Stage
from apps.educational_content.models import EducationalContent
from apps.educational_groups.models import Group, GroupMember, MemberRole
from apps.festivals.models import Festival, FestivalResult
from apps.news.models import News, NewsCategory
from apps.organizations.models import Organization, OrganizationKind
from apps.people.models import Person
from apps.question_bank.models import Question, QuestionOption
from apps.teacher_resources.models import TeacherResource
from apps.webinars.models import Webinar, WebinarParticipant

PW = "S3cure-pass-123"


def past(days=1):
    return timezone.now() - timedelta(days=days)


def pub(**kw):
    return {"status": PublishStatus.PUBLISHED, "published_at": past(), **kw}


# بخش‌های محتوایی که در تست‌ها به همکار داده می‌شود (معادل نویسنده/سرگروهِ قبلی)
CONTENT_PERMS = ("news", "webinars", "teacher-resources", "educational-content", "question-bank", "festivals", "reports")


def mgmt(prefix, total=0, initial=0):
    """فیلدهای Management Form برای POSTِ formset."""
    return {
        f"{prefix}-TOTAL_FORMS": str(total), f"{prefix}-INITIAL_FORMS": str(initial),
        f"{prefix}-MIN_NUM_FORMS": "0", f"{prefix}-MAX_NUM_FORMS": "1000",
    }


class BaseTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.stage = Stage.objects.create(name="متوسطه دوم")
        cls.course = Course.objects.create(stage=cls.stage, name="فیزیک")
        cls.grade = Grade.objects.create(stage=cls.stage, name="دهم")
        cls.admin = User.objects.create_user("admin1", password=PW, role=Role.ADMIN)
        cls.viewer = User.objects.create_user("viewer1", password=PW)
        cls.author1 = User.objects.create_user("author1", password=PW, role=Role.STAFF, module_perms=list(CONTENT_PERMS))
        cls.author2 = User.objects.create_user("author2", password=PW, role=Role.STAFF, module_perms=list(CONTENT_PERMS))
        cls.head = User.objects.create_user("head1", password=PW, role=Role.STAFF, module_perms=[*CONTENT_PERMS, "educational-groups"])
        cls.group_a = Group.objects.create(name="گروه الف", stage=cls.stage, **pub())
        cls.group_b = Group.objects.create(name="گروه ب", stage=cls.stage, **pub())
        cls.head_person = Person.objects.create(first_name="سر", last_name="گروه", user=cls.head)
        GroupMember.objects.create(group=cls.group_a, person=cls.head_person, role=MemberRole.HEAD)

    def setUp(self):
        cache.clear()

    def login(self, user):
        self.client.force_login(user)
        return self.client

    def person(self, i):
        return Person.objects.create(first_name=f"نام{i}", last_name=f"فامیل{i}")

    def news(self, i=0, **kw):
        kw.setdefault("slug", f"news-{i}-{News.objects.count()}")
        return News.objects.create(title=kw.pop("title", f"خبر {i}"), **{**pub(), **kw})

    def webinar(self, i=0, **kw):
        s = timezone.now() + timedelta(days=i + 1)
        kw.setdefault("slug", f"webinar-{i}-{Webinar.objects.count()}")
        return Webinar.objects.create(title=f"وبینار {i}", starts_at=s, ends_at=s + timedelta(hours=1), **{**pub(), **kw})

    def resource(self, i=0, **kw):
        kw.setdefault("slug", f"res-{i}-{TeacherResource.objects.count()}")
        return TeacherResource.objects.create(title=f"منبع {i}", **{**pub(), **kw})

    def content(self, i=0, **kw):
        kw.setdefault("slug", f"cnt-{i}-{EducationalContent.objects.count()}")
        defaults = {"title": f"محتوا {i}", "course": self.course, "grade": self.grade}
        return EducationalContent.objects.create(**{**defaults, **pub(), **kw})

    def question(self, i=0, **kw):
        defaults = {"title": f"سؤال {i}", "text": f"<p>سؤال {i}</p>", "course": self.course, "grade": self.grade}
        q = Question.objects.create(**{**defaults, **pub(), **kw})
        QuestionOption.objects.create(question=q, text="الف", is_correct=True)
        QuestionOption.objects.create(question=q, text="ب")
        return q

    def festival(self, i=0, **kw):
        kw.setdefault("slug", f"fest-{i}-{Festival.objects.count()}")
        return Festival.objects.create(title=f"جشنواره {i}", **{**pub(), **kw})

    def org(self, i=0, kind=OrganizationKind.SECRETARIAT, **kw):
        kw.setdefault("slug", f"org-{i}-{Organization.objects.count()}")
        return Organization.objects.create(name=f"دبیرخانه {i}", kind=kind, **{**pub(), **kw})
