from django.contrib.contenttypes.models import ContentType
from django.core.cache import cache
from django.core.files.base import ContentFile

from apps.core.models import Attachment
from apps.core.testing import BaseTestCase
from apps.curriculum.models import Course, Grade, Stage, StudyField

from .models import EducationalContent


class ContentPublicListTests(BaseTestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        self.field = StudyField.objects.create(name="علوم تجربی")
        self.grade11 = Grade.objects.create(stage=self.stage, name="یازدهم")
        self.chem = Course.objects.create(stage=self.stage, name="شیمی")
        self.junior = Stage.objects.create(name="متوسطه اول")
        self.a = self.content(1, title="جزوهٔ شیمی یازدهم", course=self.chem, grade=self.grade11, study_field=self.field, view_count=3)
        self.b = self.content(2, title="درسنامهٔ فیزیک دهم", view_count=30)
        self.c = self.content(3, title="ریاضی هفتم", course=Course.objects.create(stage=self.junior, name="ریاضی"), grade=None)

    def _attach(self, obj, downloads):
        att = Attachment(content_type=ContentType.objects.get_for_model(EducationalContent), object_id=obj.pk, kind="file")
        att.file.save("x.pdf", ContentFile(b"%PDF-1.4"), save=False)
        att.download_count = downloads
        att.save()

    def test_card_shows_classification_and_stats(self):
        self._attach(self.a, 4)
        html = self.client.get("/educational-content/").content.decode()
        for part in ("متوسطه دوم", "یازدهم", "علوم تجربی", "شیمی"):
            self.assertIn(f"<li>{part}</li>", html)
        self.assertIn("بازدید", html)
        self.assertIn("دریافت", html)

    def test_filter_by_stage_and_grade(self):
        titles = lambda qs: sorted(i.title for i in self.client.get("/educational-content/" + qs).context["items"])  # noqa: E731
        self.assertEqual(titles(f"?stage={self.junior.slug}"), ["ریاضی هفتم"])
        self.assertEqual(titles(f"?grade={self.grade11.pk}"), ["جزوهٔ شیمی یازدهم"])
        self.assertEqual(titles(f"?study_field={self.field.slug}"), ["جزوهٔ شیمی یازدهم"])

    def test_sort_by_downloads_does_not_double_count_with_other_joins(self):
        self._attach(self.a, 9)
        self._attach(self.a, 1)
        self._attach(self.b, 5)
        items = self.client.get("/educational-content/?sort=downloads").context["items"]
        self.assertEqual([i.pk for i in items][:2], [self.a.pk, self.b.pk])
        self.assertEqual(items[0].total_downloads, 10)
        items = self.client.get("/educational-content/?sort=popular").context["items"]
        self.assertEqual(items[0].pk, self.b.pk)

    def test_detail_shows_classification_and_download_counts(self):
        self._attach(self.a, 4)
        html = self.client.get(self.a.get_absolute_url()).content.decode()
        self.assertIn("<li>شیمی</li>", html)
        self.assertIn("دریافت", html)
