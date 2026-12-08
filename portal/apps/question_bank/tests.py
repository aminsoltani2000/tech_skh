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
