"""ورود دستی در داشبورد: مدرس وبینار، نویسنده، برچسب و درس را می‌شود تایپ کرد (بدون ثبت قبلی توسط مدیر)."""
from apps.core.models import Tag
from apps.core.testing import BaseTestCase, mgmt
from apps.curriculum.models import Course, Stage
from apps.educational_content.models import EducationalContent
from apps.news.models import News
from apps.people.models import Person
from apps.teacher_resources.models import TeacherResource
from apps.webinars.models import Webinar, WebinarParticipant

BASE = {"subtitle": "", "slug": "", "summary": "", "body": "<p>متن</p>", "cover_alt": "", "status": "draft",
        "visibility": "public", "meta_title": "", "meta_description": ""}


def webinar_data(**extra):
    return {**BASE, "title": "وبینار آزمایشی", "starts_at": "2026-12-20T10:00", "ends_at": "2026-12-20T11:00",
            "execution_level": "provincial", "audience": "", "capacity": "", "registration_url": "", "join_url": "",
            "cancel_reason": "", **mgmt("attachments"), **extra}


def row(i, **kw):
    base = {"person": "", "first_name": "", "last_name": "", "role": "instructor", "order": ""}
    return {f"participants-{i}-{k}": v for k, v in {**base, **kw}.items()}


class WebinarInstructorTests(BaseTestCase):
    def post(self, rows, **extra):
        self.login(self.admin)
        data = webinar_data(**mgmt("participants", total=len(rows)), **extra)
        for i, r in enumerate(rows):
            data.update(row(i, **r))
        return self.client.post("/dashboard/webinars/create/", data)

    def test_typed_name_creates_person_and_participant(self):
        resp = self.post([{"first_name": "علی", "last_name": "رضایی"}])
        self.assertEqual(resp.status_code, 302)
        p = Person.objects.get(first_name="علی", last_name="رضایی")
        self.assertTrue(WebinarParticipant.objects.filter(webinar=Webinar.objects.get(), person=p).exists())

    def test_typed_name_reuses_existing_person(self):
        existing = Person.objects.create(first_name="علی", last_name="رضایی")
        self.assertEqual(self.post([{"first_name": " علی ", "last_name": "رضایی"}]).status_code, 302)
        self.assertEqual(Person.objects.filter(first_name="علی", last_name="رضایی").count(), 1)
        self.assertEqual(WebinarParticipant.objects.get().person, existing)

    def test_choosing_from_list_still_works(self):
        p = self.person(1)
        self.assertEqual(self.post([{"person": p.pk}]).status_code, 302)
        self.assertEqual(WebinarParticipant.objects.get().person, p)

    def test_first_name_without_last_name_is_error(self):
        self.assertEqual(self.post([{"first_name": "علی"}]).status_code, 400)
        self.assertFalse(Person.objects.filter(first_name="علی").exists())

    def test_row_without_any_person_is_error(self):
        self.assertEqual(self.post([{"role": "host"}]).status_code, 400)

    def test_same_person_same_role_twice_is_error(self):
        resp = self.post([{"first_name": "علی", "last_name": "رضایی"}, {"first_name": "علی", "last_name": "رضایی"}])
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(Person.objects.filter(first_name="علی").exists())

    def test_blank_extra_row_is_ignored(self):
        self.assertEqual(self.post([{}]).status_code, 302)
        self.assertFalse(WebinarParticipant.objects.exists())

    def test_blank_row_with_default_order_zero_is_ignored(self):
        """مرورگر برای ردیف دست‌نخورده order=0 می‌فرستد (مقدار پیش‌فرض کادر)."""
        self.assertEqual(self.post([{"order": "0"}]).status_code, 302)
        self.assertFalse(WebinarParticipant.objects.exists())

    def test_blank_row_with_cleared_order_does_not_block_other_rows(self):
        p = self.person(1)
        resp = self.post([{"person": p.pk, "order": "0"}, {"order": ""}, {"order": ""}])
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(WebinarParticipant.objects.get().person, p)

    def test_row_with_only_a_typed_order_is_still_error(self):
        """عدد ترتیب بدون هیچ فردی یعنی ردیف ناقص است، نه ردیف خالی."""
        self.assertEqual(self.post([{"order": "5"}]).status_code, 400)
        self.assertFalse(WebinarParticipant.objects.exists())

    def test_saved_participant_order_change_is_kept(self):
        """ردیف ذخیره‌شده: تغییرِ فقط «ترتیب» باید ذخیره شود (has_changed نباید آن را نادیده بگیرد)."""
        w = self.webinar(0)
        p = self.person(2)
        wp = WebinarParticipant.objects.create(webinar=w, person=p, role="instructor", order=1)
        self.login(self.admin)
        data = webinar_data(slug=w.slug, **mgmt("participants", total=1, initial=1))
        data.update({"participants-0-id": wp.pk, "participants-0-webinar": w.pk, "participants-0-person": p.pk,
                     "participants-0-first_name": "", "participants-0-last_name": "",
                     "participants-0-role": "instructor", "participants-0-order": "7"})
        self.assertEqual(self.client.post(f"/dashboard/webinars/{w.pk}/edit/", data).status_code, 302)
        wp.refresh_from_db()
        self.assertEqual(wp.order, 7)


class ParticipantFormHasChangedTests(BaseTestCase):
    """تست واحدِ ParticipantForm.has_changed، بدون عبور از ویوی داشبورد."""

    def form(self, **fields):
        from apps.webinars.forms import ParticipantForm
        base = {"person": "", "first_name": "", "last_name": "", "role": "instructor", "order": "0"}
        return ParticipantForm(data={f"p-{k}": v for k, v in {**base, **fields}.items()}, prefix="p")

    def test_untouched_row_is_unchanged(self):
        self.assertFalse(self.form().has_changed())

    def test_cleared_order_alone_is_unchanged(self):
        self.assertFalse(self.form(order="").has_changed())

    def test_nonzero_order_is_changed(self):
        self.assertTrue(self.form(order="3").has_changed())

    def test_typed_name_is_changed_even_with_cleared_order(self):
        self.assertTrue(self.form(first_name="علی", order="").has_changed())

    def test_other_role_is_changed(self):
        self.assertTrue(self.form(role="host", order="").has_changed())


class AuthorAndTagTests(BaseTestCase):
    def test_non_admin_can_type_author_and_new_tags(self):
        self.login(self.author1)
        data = {**BASE, "title": "خبر دست‌ساز", "priority": "normal", "author_new": "سید علی موسوی",
                "tags": [], "tags_new": "آموزش، هوش مصنوعی, آموزش", **mgmt("attachments")}
        self.assertEqual(self.client.post("/dashboard/news/create/", data).status_code, 302)
        news = News.objects.get(title="خبر دست‌ساز")
        self.assertEqual((news.author.first_name, news.author.last_name), ("سید علی", "موسوی"))
        self.assertEqual(sorted(news.tags.values_list("name", flat=True)), ["آموزش", "هوش مصنوعی"])
        self.assertEqual(Tag.objects.filter(name="آموزش").count(), 1)

    def test_single_word_author_is_error(self):
        self.login(self.author1)
        data = {**BASE, "title": "خبر", "priority": "normal", "author_new": "علی", **mgmt("attachments")}
        self.assertEqual(self.client.post("/dashboard/news/create/", data).status_code, 400)
        self.assertFalse(News.objects.filter(title="خبر").exists())


class ManualCourseTests(BaseTestCase):
    def content_data(self, **extra):
        return {**BASE, "title": "محتوای تازه", "resource_kind": "note", "course": "", "grade": "", "study_field": "",
                "chapter": "", "topic": "", **mgmt("attachments"), **extra}

    def test_new_course_created_in_grade_stage(self):
        self.login(self.author1)
        resp = self.client.post("/dashboard/educational-content/create/",
                                self.content_data(grade=self.grade.pk, course_new="شیمی"))
        self.assertEqual(resp.status_code, 302)
        course = Course.objects.get(name="شیمی")
        self.assertEqual(course.stage, self.stage)
        self.assertEqual(EducationalContent.objects.get(title="محتوای تازه").course, course)

    def test_existing_course_name_is_reused(self):
        self.login(self.author1)
        before = Course.objects.count()
        resp = self.client.post("/dashboard/educational-content/create/",
                                self.content_data(grade=self.grade.pk, course_new="فیزیک"))
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(Course.objects.count(), before)

    def test_explicit_stage_without_grade(self):
        self.login(self.author1)
        other = Stage.objects.create(name="ابتدایی-آزمون")
        resp = self.client.post("/dashboard/educational-content/create/",
                                self.content_data(course_new="نقاشی", course_new_stage=other.pk))
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(Course.objects.get(name="نقاشی").stage, other)

    def test_new_course_without_any_stage_is_error(self):
        self.login(self.author1)
        resp = self.client.post("/dashboard/educational-content/create/", self.content_data(course_new="شیمی"))
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(Course.objects.filter(name="شیمی").exists())

    def test_neither_course_nor_new_course_is_error(self):
        self.login(self.author1)
        resp = self.client.post("/dashboard/educational-content/create/", self.content_data(grade=self.grade.pk))
        self.assertEqual(resp.status_code, 400)
        self.assertIn("course", resp.context["form"].errors)

    def test_teacher_resource_new_course_with_single_stage(self):
        self.login(self.author1)
        data = {**BASE, "title": "منبع تازه", "category": "", "resource_type": "article", "stages": [self.stage.pk],
                "grades": [], "courses": [], "course_new": "منطق", **mgmt("attachments")}
        self.assertEqual(self.client.post("/dashboard/teacher-resources/create/", data).status_code, 302)
        res = TeacherResource.objects.get(title="منبع تازه")
        self.assertEqual([c.name for c in res.courses.all()], ["منطق"])
