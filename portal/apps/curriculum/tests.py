from django.urls import reverse

from apps.core.testing import BaseTestCase
from apps.curriculum.models import Chapter, Course, Grade, Stage, StudyField, Topic


class CurriculumDashboardTests(BaseTestCase):
    def url(self, name, *args):
        return reverse(f"dashboard:curriculum_{name}", args=args)

    # ── دسترسی ──
    def test_only_admin_can_open(self):
        urls = [self.url("home"), self.url("list", "courses"), self.url("create", "courses")]
        for u in urls:
            self.assertEqual(self.client.get(u).status_code, 302, u)  # ناشناس → ورود
        for user in (self.viewer, self.author1, self.head):
            self.login(user)
            for u in urls:
                self.assertEqual(self.client.get(u).status_code, 403, (user.username, u))
            self.assertEqual(self.client.post(self.url("delete", "courses", self.course.pk)).status_code, 403)
        self.assertTrue(Course.objects.filter(pk=self.course.pk).exists())

    def test_unknown_entity_is_404(self):
        self.login(self.admin)
        self.assertEqual(self.client.get(self.url("list", "users")).status_code, 404)

    def test_all_pages_render_for_admin(self):
        ch = Chapter.objects.create(course=self.course, grade=self.grade, title="حرکت")
        Topic.objects.create(chapter=ch, title="سرعت")
        self.login(self.admin)
        self.assertEqual(self.client.get(self.url("home")).status_code, 200)
        for key in ("stages", "grades", "study-fields", "courses", "chapters", "topics"):
            self.assertEqual(self.client.get(self.url("list", key)).status_code, 200, key)
            self.assertEqual(self.client.get(self.url("create", key)).status_code, 200, key)
        q = f"?course={self.course.pk}&chapter={ch.pk}&stage={self.stage.pk}&q=ح"
        for key in ("grades", "courses", "chapters", "topics"):
            self.assertEqual(self.client.get(self.url("list", key) + q).status_code, 200, key)
        self.assertEqual(self.client.get(self.url("list", "courses") + "?stage=abc&page=zzz").status_code, 200)

    # ── ایجاد و ویرایش ──
    def test_create_edit_every_level(self):
        self.login(self.admin)
        r = self.client.post(self.url("create", "stages"), {"name": "ابتدایی", "slug": "", "order": 1, "is_active": "on"})
        self.assertEqual(r.status_code, 302)
        stage = Stage.objects.get(name="ابتدایی")

        self.client.post(self.url("create", "grades"), {"stage": stage.pk, "name": "اول", "order": 1})
        grade = Grade.objects.get(name="اول")
        self.client.post(self.url("create", "courses"), {"stage": stage.pk, "name": "ریاضی", "order": 1, "is_active": "on"})
        course = Course.objects.get(name="ریاضی", stage=stage)
        r = self.client.post(self.url("create", "chapters"), {"course": course.pk, "grade": grade.pk, "title": "عددها", "order": 1})
        self.assertRedirects(r, self.url("list", "chapters") + f"?course={course.pk}")
        chapter = Chapter.objects.get(title="عددها")
        self.client.post(self.url("create", "topics"), {"chapter": chapter.pk, "title": "شمارش", "order": 1})
        self.assertTrue(Topic.objects.filter(title="شمارش", chapter=chapter).exists())
        self.client.post(self.url("create", "study-fields"), {"name": "ریاضی فیزیک", "slug": "", "stages": [self.stage.pk], "order": 1})
        self.assertEqual(list(StudyField.objects.get(name="ریاضی فیزیک").stages.all()), [self.stage])

        # ویرایش: نام عوض می‌شود، اسلاگ (آدرس عمومی) ثابت می‌ماند
        slug_before = course.slug
        self.client.post(self.url("edit", "courses", course.pk), {"stage": stage.pk, "name": "ریاضیات", "order": 2, "is_active": "on"})
        course.refresh_from_db()
        self.assertEqual((course.name, course.slug), ("ریاضیات", slug_before))

    def test_stage_slug_locked_after_creation(self):
        self.login(self.admin)
        old = self.stage.slug
        self.client.post(self.url("edit", "stages", self.stage.pk),
                         {"name": "متوسطه دوم", "slug": "hacked", "order": 0, "is_active": "on"})
        self.stage.refresh_from_db()
        self.assertEqual(self.stage.slug, old)

    def test_grade_must_match_course_stage(self):
        other = Stage.objects.create(name="متوسطه اول")
        g_other = Grade.objects.create(stage=other, name="هفتم")
        self.login(self.admin)
        r = self.client.post(self.url("create", "chapters"),
                             {"course": self.course.pk, "grade": g_other.pk, "title": "فصل نامعتبر", "order": 1})
        self.assertEqual(r.status_code, 400)
        self.assertFalse(Chapter.objects.filter(title="فصل نامعتبر").exists())

    def test_duplicate_names_rejected(self):
        self.login(self.admin)
        r = self.client.post(self.url("create", "courses"), {"stage": self.stage.pk, "name": "فیزیک", "order": 1, "is_active": "on"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(Course.objects.filter(stage=self.stage, name="فیزیک").count(), 1)

    def test_create_prefilled_from_query(self):
        self.login(self.admin)
        r = self.client.get(self.url("create", "chapters") + f"?course={self.course.pk}")
        self.assertEqual(r.context["form"].initial.get("course"), self.course.pk)
        self.assertEqual(self.client.get(self.url("create", "chapters") + "?course=<script>").status_code, 200)

    # ── حذف ──
    def test_delete_blocked_when_content_uses_course(self):
        self.content(1)  # محتوایی با course=فیزیک
        self.login(self.admin)
        r = self.client.get(self.url("delete", "courses", self.course.pk))
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.context["impact"]["blocked"])
        self.assertNotContains(r, "بله، حذف شود")
        r = self.client.post(self.url("delete", "courses", self.course.pk))
        self.assertEqual(r.status_code, 302)
        self.assertTrue(Course.objects.filter(pk=self.course.pk).exists())

    def test_delete_chapter_cascades_topics_and_detaches_content(self):
        ch = Chapter.objects.create(course=self.course, grade=self.grade, title="نور")
        Topic.objects.create(chapter=ch, title="بازتاب")
        c = self.content(2, chapter=ch)
        self.login(self.admin)
        r = self.client.get(self.url("delete", "chapters", ch.pk))
        self.assertEqual(dict(r.context["impact"]["cascaded"]).get("مباحث"), 1)
        self.assertEqual(sum(n for _, n in r.context["impact"]["detached"]), 1)
        self.client.post(self.url("delete", "chapters", ch.pk))
        self.assertFalse(Chapter.objects.filter(pk=ch.pk).exists())
        self.assertFalse(Topic.objects.filter(title="بازتاب").exists())
        c.refresh_from_db()
        self.assertIsNone(c.chapter_id)  # محتوا باقی می‌ماند، فقط فصلش خالی می‌شود

    def test_get_never_deletes(self):
        self.login(self.admin)
        extra = Grade.objects.create(stage=self.stage, name="یازدهم")
        self.client.get(self.url("delete", "grades", extra.pk))
        self.assertTrue(Grade.objects.filter(pk=extra.pk).exists())

    def test_stage_with_children_cannot_be_deleted(self):
        self.login(self.admin)
        self.client.post(self.url("delete", "stages", self.stage.pk))
        self.assertTrue(Stage.objects.filter(pk=self.stage.pk).exists())

    def test_nav_link_only_for_admin(self):
        self.login(self.admin)
        self.assertContains(self.client.get("/dashboard/"), "ساختار آموزشی")
        self.login(self.author1)
        self.assertNotContains(self.client.get("/dashboard/"), "ساختار آموزشی")
