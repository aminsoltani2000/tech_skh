from django.db import IntegrityError, transaction
from django.test import TestCase

from apps.curriculum.models import Chapter, Course, Grade, Stage

from .models import Question, QuestionOption, QuestionType


class QuestionTests(TestCase):
    def setUp(self):
        self.stage = Stage.objects.create(name="متوسطه دوم")
        self.course = Course.objects.create(stage=self.stage, name="فیزیک")

    def test_db_allows_only_one_correct_option(self):
        q = Question.objects.create(course=self.course, text="<p>q</p>")
        QuestionOption.objects.create(question=q, text="a", is_correct=True)
        with self.assertRaises(IntegrityError), transaction.atomic():
            QuestionOption.objects.create(question=q, text="b", is_correct=True)

    def test_validate_options(self):
        from django.core.exceptions import ValidationError

        q = Question.objects.create(course=self.course, text="q", question_type=QuestionType.MULTIPLE_CHOICE)
        QuestionOption.objects.create(question=q, text="a", is_correct=True)
        with self.assertRaises(ValidationError):
            q.validate_options()  # فقط یک گزینه
        QuestionOption.objects.create(question=q, text="b")
        q.validate_options()

    def test_curriculum_consistency(self):
        from django.core.exceptions import ValidationError

        other = Course.objects.create(stage=self.stage, name="شیمی")
        ch = Chapter.objects.create(course=other, title="فصل ۱")
        q = Question(course=self.course, text="q", chapter=ch)
        with self.assertRaises(ValidationError):
            q.full_clean()

    def test_course_slug_unique_per_stage_not_global(self):
        s2 = Stage.objects.create(name="متوسطه اول")
        c2 = Course.objects.create(stage=s2, name="فیزیک")
        self.assertEqual(self.course.slug, c2.slug)


from django.core.cache import cache  # noqa: E402

from apps.core.models import Attachment  # noqa: E402
from apps.core.testing import BaseTestCase  # noqa: E402
from apps.curriculum.models import StudyField  # noqa: E402
from django.contrib.contenttypes.models import ContentType  # noqa: E402
from django.core.files.base import ContentFile  # noqa: E402


class QuestionPublicListTests(BaseTestCase):
    """عنوان + طبقه‌بندی، فیلتر، مرتب‌سازی بر اساس بازدید/دریافت."""

    def setUp(self):
        super().setUp()
        cache.clear()
        self.field = StudyField.objects.create(name="علوم تجربی")
        self.chem = Course.objects.create(stage=self.stage, name="شیمی")
        self.grade11 = Grade.objects.create(stage=self.stage, name="یازدهم")
        self.a = self.question(1, title="نمونه سؤال شیمی یازدهم تجربی فصل ۱ و ۲ و ۳", course=self.chem, grade=self.grade11,
                               study_field=self.field, summary="آزمون میان‌ترم", view_count=5)
        self.b = self.question(2, title="نمونه سؤال فیزیک دهم", view_count=50)

    def _attach(self, q, downloads):
        ct = ContentType.objects.get_for_model(Question)
        att = Attachment(content_type=ct, object_id=q.pk, kind="file", title="فایل", is_primary=False)
        att.file.save("x.pdf", ContentFile(b"%PDF-1.4"), save=False)
        att.download_count = downloads
        att.save()

    def test_title_and_classification_shown_not_question_text(self):
        html = self.client.get("/question-bank/").content.decode()
        self.assertIn("نمونه سؤال شیمی یازدهم تجربی فصل ۱ و ۲ و ۳", html)
        for part in ("متوسطه دوم", "یازدهم", "علوم تجربی", "شیمی"):
            self.assertIn(f"<li>{part}</li>", html)
        self.assertNotIn("<p>سؤال 1</p>", html)

    def test_classification_order(self):
        self.assertEqual(self.a.classification_parts, ["متوسطه دوم", "یازدهم", "علوم تجربی", "شیمی"])

    def test_filters(self):
        def titles(qs):
            return [i.title for i in self.client.get("/question-bank/" + qs).context["items"]]
        self.assertEqual(titles(f"?grade={self.grade11.pk}"), [self.a.title])
        self.assertEqual(titles(f"?study_field={self.field.slug}"), [self.a.title])
        self.assertEqual(titles(f"?course={self.chem.pk}"), [self.a.title])
        self.assertEqual(titles(f"?stage={self.stage.slug}").__len__(), 2)
        self.assertEqual(titles("?q=یازدهم"), [self.a.title])      # جستجو در عنوان
        self.assertEqual(titles("?q=میان‌ترم"), [self.a.title])    # جستجو در توضیحات

    def test_sort_by_views_and_downloads(self):
        self._attach(self.a, 7)
        self._attach(self.b, 1)
        views = [i.pk for i in self.client.get("/question-bank/?sort=popular").context["items"]]
        self.assertEqual(views, [self.b.pk, self.a.pk])
        downs = self.client.get("/question-bank/?sort=downloads").context["items"]
        self.assertEqual([i.pk for i in downs], [self.a.pk, self.b.pk])
        self.assertEqual(downs[0].total_downloads, 7)

    def test_detail_counts_view_once_and_shows_stats(self):
        url = self.a.get_absolute_url()
        self.client.get(url, HTTP_USER_AGENT="Mozilla/5.0")
        self.client.get(url, HTTP_USER_AGENT="Mozilla/5.0")   # همان آی‌پی در ۳۰ دقیقه: شمرده نمی‌شود
        self.a.refresh_from_db()
        self.assertEqual(self.a.view_count, 6)
        self.assertIn("بازدید", self.client.get(url).content.decode())
