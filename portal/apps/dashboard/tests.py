from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import Client, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.core.models import PublishStatus
from apps.core.testing import BaseTestCase, PW, mgmt
from apps.educational_groups.models import Group
from apps.news.models import News
from apps.question_bank.models import Question, QuestionType


def news_post(title="خبر تازه", **extra):
    data = {
        "title": title, "subtitle": "", "slug": "", "summary": "", "body": "<p>متن</p>", "cover_alt": "",
        "priority": "normal", "status": "draft", "visibility": "public", "meta_title": "", "meta_description": "",
        **mgmt("attachments"),
    }
    data.update(extra)
    return data


class AccessTests(BaseTestCase):
    def test_anonymous_redirects_to_login(self):
        for url in ("/dashboard/", "/dashboard/news/", "/dashboard/news/create/", "/dashboard/contact-messages/"):
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 302, url)
            self.assertIn("/accounts/login/", resp["Location"])

    def test_viewer_gets_403_everywhere(self):
        self.login(self.viewer)
        n = self.news(1)
        for url in ("/dashboard/", "/dashboard/news/", "/dashboard/news/create/", f"/dashboard/news/{n.pk}/edit/",
                    "/dashboard/contact-messages/"):
            self.assertEqual(self.client.get(url).status_code, 403, url)

    def test_django_admin_closed_to_non_admin_roles(self):
        for u in (self.viewer, self.author1, self.head):
            self.login(u)
            self.assertEqual(self.client.get("/admin/").status_code, 302)

    def test_only_admin_sees_admin_only_modules(self):
        self.login(self.author1)
        self.assertEqual(self.client.get("/dashboard/organizations/").status_code, 403)
        self.assertEqual(self.client.get("/dashboard/contact-messages/").status_code, 403)
        self.login(self.admin)
        self.assertEqual(self.client.get("/dashboard/organizations/").status_code, 200)

    def test_author_cannot_open_groups_module(self):
        self.login(self.author1)
        self.assertEqual(self.client.get("/dashboard/educational-groups/").status_code, 403)


class ObjectLevelPermissionTests(BaseTestCase):
    def setUp(self):
        super().setUp()
        self.n1 = self.news(1, status=PublishStatus.DRAFT, published_at=None, created_by=self.author1)
        self.n2 = self.news(2, status=PublishStatus.DRAFT, published_at=None, created_by=self.author2)
        self.n_a = self.news(3, status=PublishStatus.DRAFT, published_at=None, created_by=self.admin)
        self.n_a.groups.add(self.group_a)
        self.n_b = self.news(4, status=PublishStatus.DRAFT, published_at=None, created_by=self.admin)
        self.n_b.groups.add(self.group_b)

    def edit(self, n):
        return f"/dashboard/news/{n.pk}/edit/"

    def test_author_sees_only_own(self):
        self.login(self.author1)
        resp = self.client.get("/dashboard/news/")
        titles = [r["obj"].title for r in resp.context["rows"]]
        self.assertEqual(titles, [self.n1.title])

    def test_idor_author_cannot_touch_others(self):
        self.login(self.author1)
        self.assertEqual(self.client.get(self.edit(self.n2)).status_code, 404)
        self.assertEqual(self.client.post(self.edit(self.n2), news_post("هک")).status_code, 404)
        self.assertEqual(self.client.get(f"/dashboard/news/{self.n2.pk}/delete/").status_code, 404)
        self.n2.refresh_from_db()
        self.assertNotEqual(self.n2.title, "هک")

    def test_staff_never_gets_other_peoples_content_via_group(self):
        """محدودیتی بین گروه‌ها نیست و عضویت در گروه هم دسترسی به محتوای دیگران نمی‌دهد: هر همکار فقط محتوای خودش."""
        self.login(self.head)
        self.assertEqual(self.client.get(self.edit(self.n_a)).status_code, 404)
        self.assertEqual(self.client.get(self.edit(self.n_b)).status_code, 404)
        self.assertEqual(list(self.client.get("/dashboard/news/").context["rows"]), [])
        mine = self.news(9, status=PublishStatus.DRAFT, published_at=None, created_by=self.head)
        self.assertEqual(self.client.get(self.edit(mine)).status_code, 200)

    def test_staff_can_put_content_under_any_group(self):
        """سرگروه شیمی می‌تواند با هر نام گروهی محتوا بگذارد (بدون محدودیت میان گروه‌ها)."""
        self.login(self.head)
        resp = self.client.post("/dashboard/news/create/", news_post("با گروه ب", groups=[self.group_b.pk]))
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(list(News.objects.get(title="با گروه ب").groups.all()), [self.group_b])

    def test_author_cannot_edit_after_publish(self):
        self.n1.status = PublishStatus.PUBLISHED
        self.n1.save()
        self.login(self.author1)
        self.assertEqual(self.client.get(self.edit(self.n1)).status_code, 403)
        self.assertEqual(self.client.post(self.edit(self.n1), news_post("تغییر")).status_code, 403)

    def test_admin_edits_anything(self):
        self.login(self.admin)
        for n in (self.n1, self.n2, self.n_a, self.n_b):
            self.assertEqual(self.client.get(self.edit(n)).status_code, 200)

    def test_group_intro_permission_edits_any_group_with_limited_fields(self):
        self.login(self.head)
        self.assertEqual(self.client.get("/dashboard/educational-groups/").status_code, 200)
        rows = {r["obj"] for r in self.client.get("/dashboard/educational-groups/").context["rows"]}
        self.assertEqual(rows, {self.group_a, self.group_b})
        self.assertEqual(self.client.get(f"/dashboard/educational-groups/{self.group_b.pk}/edit/").status_code, 200)
        data = {"summary": "معرفی تازه", "description": "<p>x</p>", "name": "نام هک‌شده", "status": "archived", **mgmt("contacts")}
        resp = self.client.post(f"/dashboard/educational-groups/{self.group_a.pk}/edit/", data)
        self.assertEqual(resp.status_code, 302)
        self.group_a.refresh_from_db()
        self.assertEqual(self.group_a.summary, "معرفی تازه")
        self.assertEqual(self.group_a.name, "گروه الف")          # فیلد خارج از فرم تغییر نمی‌کند
        self.assertEqual(self.group_a.status, PublishStatus.PUBLISHED)
        self.assertEqual(self.client.get("/dashboard/educational-groups/create/").status_code, 403)


class CreateAndWorkflowTests(BaseTestCase):
    def test_author_create_is_draft_and_sensitive_fields_ignored(self):
        self.login(self.author1)
        resp = self.client.post("/dashboard/news/create/", news_post(is_featured="on", is_pinned="on", visibility="private", published_at="2020-01-01T10:00"))
        self.assertEqual(resp.status_code, 302)
        n = News.objects.get(title="خبر تازه")
        self.assertEqual(n.created_by, self.author1)
        self.assertEqual(n.status, PublishStatus.DRAFT)
        self.assertFalse(n.is_featured)
        self.assertEqual(n.visibility, "public")
        self.assertIsNone(n.published_at)

    def test_author_cannot_publish_through_form(self):
        self.login(self.author1)
        resp = self.client.post("/dashboard/news/create/", news_post(status="published"))
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(News.objects.filter(title="خبر تازه").exists())

    def test_author_can_submit_for_review(self):
        self.login(self.author1)
        self.client.post("/dashboard/news/create/", news_post(status="review"))
        self.assertEqual(News.objects.get(title="خبر تازه").status, PublishStatus.REVIEW)

    def test_admin_publish_action_flow(self):
        n = self.news(1, status=PublishStatus.REVIEW, published_at=None, created_by=self.author1)
        self.login(self.author1)
        self.assertEqual(self.client.post(f"/dashboard/news/{n.pk}/publish/").status_code, 403)
        self.login(self.admin)
        self.assertEqual(self.client.get(f"/dashboard/news/{n.pk}/publish/").status_code, 405)  # GET تغییر نمی‌دهد
        self.assertEqual(self.client.post(f"/dashboard/news/{n.pk}/publish/").status_code, 302)
        n.refresh_from_db()
        self.assertEqual(n.status, PublishStatus.PUBLISHED)
        self.assertIsNotNone(n.published_at)
        self.assertContains(Client().get("/news/"), n.title)

    def test_create_with_valid_attachment_is_atomic_success(self):
        self.login(self.author1)
        data = news_post(**{**mgmt("attachments", 1), "attachments-0-kind": "file", "attachments-0-role": "general",
                            "attachments-0-order": "0", "attachments-0-file": SimpleUploadedFile("a.pdf", b"%PDF-1.4\n%%EOF")})
        self.assertEqual(self.client.post("/dashboard/news/create/", data).status_code, 302)
        n = News.objects.get(title="خبر تازه")
        self.assertEqual(n.attachments.count(), 1)

    def test_executable_upload_rejected_and_nothing_saved(self):
        self.login(self.author1)
        data = news_post(**{**mgmt("attachments", 1), "attachments-0-kind": "file", "attachments-0-role": "general",
                            "attachments-0-order": "0", "attachments-0-file": SimpleUploadedFile("evil.exe", b"MZ")})
        resp = self.client.post("/dashboard/news/create/", data)
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(News.objects.filter(title="خبر تازه").exists())

    def test_two_primary_attachments_rejected(self):
        self.login(self.author1)
        extra = {**mgmt("attachments", 2)}
        for i in range(2):
            extra.update({f"attachments-{i}-kind": "file", f"attachments-{i}-role": "general", f"attachments-{i}-order": str(i),
                          f"attachments-{i}-is_primary": "on", f"attachments-{i}-file": SimpleUploadedFile(f"{i}.pdf", b"%PDF-1.4\n%%EOF")})
        resp = self.client.post("/dashboard/news/create/", news_post(**extra))
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(News.objects.filter(title="خبر تازه").exists())

    def test_javascript_url_in_attachment_rejected(self):
        self.login(self.author1)
        data = news_post(**{**mgmt("attachments", 1), "attachments-0-kind": "link", "attachments-0-role": "general",
                            "attachments-0-order": "0", "attachments-0-external_url": "javascript:alert(1)"})
        self.assertEqual(self.client.post("/dashboard/news/create/", data).status_code, 400)

    def test_duplicate_slug_is_validation_error_not_500(self):
        self.news(1, slug="taken")
        self.login(self.admin)
        resp = self.client.post("/dashboard/news/create/", news_post(slug="taken"))
        self.assertEqual(resp.status_code, 400)

    def test_script_in_body_is_sanitized_on_save(self):
        self.login(self.author1)
        self.client.post("/dashboard/news/create/", news_post(body="<p>x</p><script>alert(1)</script>"))
        self.assertNotIn("script", News.objects.get(title="خبر تازه").body)

    def test_author_slug_locked_after_creation(self):
        self.login(self.author1)
        self.client.post("/dashboard/news/create/", news_post(slug="my-slug"))
        n = News.objects.get(title="خبر تازه")
        self.client.post(f"/dashboard/news/{n.pk}/edit/", news_post(slug="changed-slug", **mgmt("attachments")))
        n.refresh_from_db()
        self.assertEqual(n.slug, "my-slug")


class QuestionDashboardTests(BaseTestCase):
    def qdata(self, with_file=True, **kw):
        d = {"title": "نمونه سؤال فیزیک دهم", "summary": "۴۰ سؤال از فصل ۱", "course": self.course.pk, "status": "draft",
             "visibility": "public", **mgmt("attachments", 1 if with_file else 0)}
        if with_file:
            d.update({"attachments-0-kind": "file", "attachments-0-role": "general", "attachments-0-order": "0",
                      "attachments-0-file": SimpleUploadedFile("q.pdf", b"%PDF-1.4\n%%EOF")})
        return {**d, **kw}

    def test_question_is_a_titled_file(self):
        self.login(self.author1)
        self.assertEqual(self.client.post("/dashboard/question-bank/create/", self.qdata()).status_code, 302)
        q = Question.objects.get()
        self.assertEqual(q.title, "نمونه سؤال فیزیک دهم")
        self.assertEqual(q.attachments.count(), 1)

    def test_file_is_required(self):
        self.login(self.author1)
        self.assertEqual(self.client.post("/dashboard/question-bank/create/", self.qdata(with_file=False)).status_code, 400)
        self.assertFalse(Question.objects.exists())

    def test_title_and_summary_are_required(self):
        self.login(self.author1)
        self.assertEqual(self.client.post("/dashboard/question-bank/create/", self.qdata(title="")).status_code, 400)
        self.assertEqual(self.client.post("/dashboard/question-bank/create/", self.qdata(summary="")).status_code, 400)


class QuestionManualEntryTests(QuestionDashboardTests):
    """فصل، مبحث و سال تحصیلی را می‌شود تایپ کرد."""

    def post(self, **kw):
        self.login(self.author1)
        return self.client.post("/dashboard/question-bank/create/", self.qdata(**kw))

    def test_typed_chapter_topic_and_year_are_created(self):
        from apps.core.models import AcademicYear
        from apps.curriculum.models import Chapter, Topic

        r = self.post(chapter_new="فصل ۱ — مولکول‌ها", topic_new="صابون", academic_year_new="۱۴۰۶-۱۴۰۷")
        self.assertEqual(r.status_code, 302)
        q = Question.objects.get()
        self.assertEqual((q.chapter.title, q.chapter.course_id), ("فصل ۱ — مولکول‌ها", self.course.pk))
        self.assertEqual((q.topic.title, q.topic.chapter_id), ("صابون", q.chapter_id))
        self.assertEqual(q.academic_year.start_year, 1406)
        self.assertEqual(Chapter.objects.count(), 1)
        self.assertEqual(Topic.objects.count(), 1)

    def test_no_dropdown_for_chapter_topic_year_but_course_stays_a_list(self):
        from apps.question_bank.forms import QuestionForm

        f = QuestionForm(user=self.admin)
        for gone in ("chapter", "topic", "academic_year"):
            self.assertNotIn(gone, f.fields)
        for typed in ("chapter_new", "topic_new", "academic_year_new"):
            self.assertIn(typed, f.fields)
        self.assertIn("course", f.fields)
        self.assertEqual(f.fields["course"].widget.__class__.__name__, "Select")

    def test_edit_shows_saved_values_and_empty_text_clears_them(self):
        self.assertEqual(self.post(chapter_new="فصل ۳", topic_new="اسید", academic_year_new="1405").status_code, 302)
        q = Question.objects.get()
        html = self.client.get(f"/dashboard/question-bank/{q.pk}/edit/").content.decode()
        for value in ("فصل ۳", "اسید", "1405-1406"):
            self.assertIn(f'value="{value}"', html)
        data = self.qdata(chapter_new="", topic_new="", academic_year_new="",
                          **{"attachments-0-file": SimpleUploadedFile("b.pdf", b"%PDF-1.4\n%%EOF")})
        self.assertEqual(self.client.post(f"/dashboard/question-bank/{q.pk}/edit/", data).status_code, 302)
        q.refresh_from_db()
        self.assertEqual((q.chapter, q.topic, q.academic_year), (None, None, None))

    def test_changing_course_does_not_trip_over_old_chapter(self):
        from apps.curriculum.models import Course

        self.post(chapter_new="فصل ۳")
        q = Question.objects.get()
        other = Course.objects.create(stage=self.stage, name="زیست")
        data = self.qdata(course=other.pk, chapter_new="فصل ۱",
                          **{"attachments-0-file": SimpleUploadedFile("c.pdf", b"%PDF-1.4\n%%EOF")})
        self.assertEqual(self.client.post(f"/dashboard/question-bank/{q.pk}/edit/", data).status_code, 302)
        q.refresh_from_db()
        self.assertEqual((q.course_id, q.chapter.course_id), (other.pk, other.pk))

    def test_existing_ones_are_reused_not_duplicated(self):
        from apps.core.models import AcademicYear
        from apps.curriculum.models import Chapter

        Chapter.objects.create(course=self.course, title="فصل ۲")
        AcademicYear.objects.create(start_year=1405)
        self.assertEqual(self.post(chapter_new="فصل ۲", academic_year_new="1405").status_code, 302)
        self.assertEqual(Chapter.objects.count(), 1)
        self.assertEqual(AcademicYear.objects.count(), 1)
        self.assertEqual(self.post(chapter_new="فصل ۲", academic_year_new="1405").status_code, 302)
        self.assertEqual(Chapter.objects.count(), 1)

    def test_chapter_with_new_course(self):
        r = self.post(course="", course_new="شیمی", course_new_stage=self.stage.pk, chapter_new="فصل ۱")
        self.assertEqual(r.status_code, 302)
        q = Question.objects.get()
        self.assertEqual((q.course.name, q.chapter.course_id), ("شیمی", q.course_id))

    def test_topic_needs_chapter_and_bad_year_rejected(self):
        self.assertEqual(self.post(topic_new="صابون").status_code, 400)
        self.assertEqual(self.post(academic_year_new="abc").status_code, 400)
        self.assertEqual(self.post(academic_year_new="1406-1409").status_code, 400)
        self.assertFalse(Question.objects.exists())

    def test_form_page_shows_manual_fields(self):
        self.login(self.author1)
        html = self.client.get("/dashboard/question-bank/create/").content.decode()
        for name in ("chapter_new", "topic_new", "academic_year_new"):
            self.assertIn(f'name="{name}"', html)
        self.login(self.author1)
        self.assertIn('name="chapter_new"', self.client.get("/dashboard/educational-content/create/").content.decode())

    def test_chapter_new_needs_a_course(self):
        self.assertEqual(self.post(course="", chapter_new="فصل ۱").status_code, 400)


class DeleteTests(BaseTestCase):
    def test_get_never_deletes_and_post_soft_deletes(self):
        n = self.news(1, status=PublishStatus.DRAFT, published_at=None, created_by=self.author1)
        self.login(self.author1)
        self.assertEqual(self.client.get(f"/dashboard/news/{n.pk}/delete/").status_code, 200)
        n.refresh_from_db()
        self.assertIsNone(n.deleted_at)
        self.assertEqual(self.client.post(f"/dashboard/news/{n.pk}/delete/").status_code, 302)
        n.refresh_from_db()
        self.assertIsNotNone(n.deleted_at)
        self.assertTrue(News.objects.filter(pk=n.pk).exists())          # حذف نرم
        self.assertEqual(self.client.get(f"/dashboard/news/{n.pk}/edit/").status_code, 404)

    def test_deleting_group_does_not_delete_related_content(self):
        n = self.news(1)
        n.groups.add(self.group_a)
        self.login(self.admin)
        self.client.post(f"/dashboard/educational-groups/{self.group_a.pk}/delete/")
        self.assertTrue(News.objects.filter(pk=n.pk, deleted_at__isnull=True).exists())
        self.assertEqual(self.client.get(self.group_a.get_absolute_url()).status_code, 404)

    def test_author_cannot_delete_published_or_others(self):
        n = self.news(1, created_by=self.author1)      # منتشرشده
        self.login(self.author1)
        self.assertEqual(self.client.post(f"/dashboard/news/{n.pk}/delete/").status_code, 403)
        m = self.news(2, status=PublishStatus.DRAFT, published_at=None, created_by=self.author2)
        self.assertEqual(self.client.post(f"/dashboard/news/{m.pk}/delete/").status_code, 404)

    def test_soft_deleted_slug_stays_reserved(self):
        n = self.news(1, slug="reserved")
        n.soft_delete(self.admin)
        self.assertEqual(self.client.get("/news/reserved/").status_code, 404)
        self.assertEqual(self.news(2, title="x").slug.startswith("reserved"), False)


class CsrfTests(BaseTestCase):
    def test_post_without_csrf_token_is_rejected(self):
        c = Client(enforce_csrf_checks=True)
        c.force_login(self.admin)
        n = self.news(1)
        for url in (f"/dashboard/news/{n.pk}/delete/", f"/dashboard/news/{n.pk}/publish/", "/dashboard/news/create/", "/accounts/logout/"):
            self.assertEqual(c.post(url, {}).status_code, 403, url)


class DashboardQueryTests(BaseTestCase):
    def test_list_query_count_constant(self):
        self.login(self.admin)
        for i in range(3):
            self.news(i, created_by=self.author1)
        self.client.get("/dashboard/news/")
        with CaptureQueriesContext(connection) as a:
            self.client.get("/dashboard/news/")
        for i in range(3, 20):
            self.news(i, created_by=self.author2)
        with CaptureQueriesContext(connection) as b:
            self.client.get("/dashboard/news/")
        self.assertEqual(len(a), len(b))

    def test_form_page_choices_do_not_scale_with_formsets(self):
        from apps.webinars.models import WebinarParticipant
        w = self.webinar(1)
        for i in range(2):
            WebinarParticipant.objects.create(webinar=w, person=self.person(i), role="guest")
        self.login(self.admin)
        self.client.get(f"/dashboard/webinars/{w.pk}/edit/")
        with CaptureQueriesContext(connection) as a:
            self.client.get(f"/dashboard/webinars/{w.pk}/edit/")
        for i in range(2, 12):
            WebinarParticipant.objects.create(webinar=w, person=self.person(i), role="guest")
        with CaptureQueriesContext(connection) as b:
            self.client.get(f"/dashboard/webinars/{w.pk}/edit/")
        self.assertEqual(len(a), len(b))

    def test_home_counts(self):
        self.login(self.admin)
        self.news(1)
        self.assertEqual(self.client.get("/dashboard/").status_code, 200)


# ───────────────────────── پنل پیشرفته: آمار، سیستم، کاربران، عملیات گروهی ─────────────────────────
class AdvancedPanelTests(BaseTestCase):
    def test_analytics_system_users_are_admin_only(self):
        urls = ("/dashboard/analytics/", "/dashboard/system/", "/dashboard/system/stats.json", "/dashboard/users/",
                "/dashboard/users/create/")
        self.login(self.author1)
        for u in urls:
            self.assertEqual(self.client.get(u).status_code, 403, u)
        self.client.logout()
        for u in urls:
            self.assertEqual(self.client.get(u).status_code, 302, u)
        self.login(self.admin)
        for u in urls:
            self.assertEqual(self.client.get(u).status_code, 200, u)

    def test_system_stats_json_shape(self):
        self.login(self.admin)
        data = self.client.get("/dashboard/system/stats.json").json()
        for key in ("cpu", "ram", "disk", "process_rss"):
            self.assertIn(key, data)

    def test_home_for_author_has_no_admin_blocks(self):
        self.login(self.author1)
        html = self.client.get("/dashboard/").content.decode()
        self.assertNotIn("وضعیت سرور", html)
        self.assertNotIn("/dashboard/users/", html)

    @override_settings(TRAFFIC_BUFFER=False)
    def test_traffic_middleware_counts_humans_only(self):
        from apps.dashboard.models import DailyTraffic

        c = Client(HTTP_USER_AGENT="Mozilla/5.0 (X11; Linux) Firefox/120")
        c.get("/")
        c.get("/")
        Client(HTTP_USER_AGENT="Googlebot/2.1").get("/")
        Client().get("/")  # بدون مرورگر = ربات
        row = DailyTraffic.objects.get()
        self.assertEqual((row.views, row.visitors), (2, 1))
        c.get("/dashboard/")  # داشبورد شمرده نمی‌شود
        self.assertEqual(DailyTraffic.objects.get().views, 2)

    @override_settings(TRAFFIC_BUFFER=False)
    def test_dashboard_staff_not_counted(self):
        from apps.dashboard.models import DailyTraffic

        c = Client(HTTP_USER_AGENT="Mozilla/5.0 Firefox/120")
        c.force_login(self.admin)
        c.get("/")
        self.assertFalse(DailyTraffic.objects.exists())

    def test_bulk_publish_and_delete(self):
        a, b = self.news(1, status="draft"), self.news(2, status="draft")
        self.login(self.admin)
        r = self.client.post("/dashboard/news/bulk/", {"action": "publish", "ids": [a.pk, b.pk]})
        self.assertEqual(r.status_code, 302)
        a.refresh_from_db(), b.refresh_from_db()
        self.assertEqual((a.status, b.status), ("published", "published"))
        self.client.post("/dashboard/news/bulk/", {"action": "delete", "ids": [a.pk]})
        a.refresh_from_db()
        self.assertIsNotNone(a.deleted_at)

    def test_author_cannot_bulk_publish_or_touch_others(self):
        mine = self.news(1, status="draft", created_by=self.author1)
        other = self.news(2, status="draft", created_by=self.author2)
        self.login(self.author1)
        self.assertEqual(self.client.post("/dashboard/news/bulk/", {"action": "publish", "ids": [mine.pk]}).status_code, 403)
        self.client.post("/dashboard/news/bulk/", {"action": "delete", "ids": [mine.pk, other.pk]})
        mine.refresh_from_db(), other.refresh_from_db()
        self.assertIsNotNone(mine.deleted_at)
        self.assertIsNone(other.deleted_at)

    def test_bulk_redirect_is_not_open(self):
        n = self.news(1)
        self.login(self.admin)
        r = self.client.post("/dashboard/news/bulk/", {"action": "archive", "ids": [n.pk], "next": "https://evil.example/"})
        self.assertTrue(r["Location"].startswith("/dashboard/news/"))

    def test_list_sort_and_filter_do_not_crash(self):
        self.news(1)
        self.login(self.admin)
        for qs in ("?sort=-view_count", "?sort=title", "?sort=bogus", "?status=draft&q=خبر", "?status=bogus"):
            self.assertEqual(self.client.get("/dashboard/news/" + qs).status_code, 200, qs)

    def test_save_and_continue_redirects_to_edit(self):
        self.login(self.admin)
        r = self.client.post("/dashboard/news/create/", news_post("ادامه", slug="continue-me", _continue="1"))
        n = News.objects.get(slug="continue-me")
        self.assertRedirects(r, f"/dashboard/news/{n.pk}/edit/", fetch_redirect_response=False)

    def test_admin_creates_user_and_cannot_demote_self(self):
        from apps.accounts.models import User

        self.login(self.admin)
        data = {"username": "newbie", "first_name": "نو", "last_name": "کاربر", "email": "", "phone": "", "role": "staff",
                "module_perms": ["news"], "is_active": "on", "password1": "Zx9-strong-pass-77", "password2": "Zx9-strong-pass-77"}
        self.assertEqual(self.client.post("/dashboard/users/create/", data).status_code, 302)
        self.assertTrue(User.objects.get(username="newbie").check_password("Zx9-strong-pass-77"))
        bad = {"username": "admin1", "first_name": "م", "last_name": "د", "role": "staff", "module_perms": ["news"], "is_active": "on", "password1": "", "password2": ""}
        r = self.client.post(f"/dashboard/users/{self.admin.pk}/edit/", bad)
        self.assertEqual(r.status_code, 400)
        self.admin.refresh_from_db()
        self.assertEqual(self.admin.role, "admin")

    def test_new_user_requires_password(self):
        self.login(self.admin)
        r = self.client.post("/dashboard/users/create/", {"username": "nopass", "first_name": "ب", "last_name": "گ", "role": "staff", "module_perms": ["news"], "is_active": "on"})
        self.assertEqual(r.status_code, 400)

    def test_password_change(self):
        self.login(self.author1)
        r = self.client.post("/dashboard/password/", {"old_password": PW, "new_password1": "Another-pass-4455", "new_password2": "Another-pass-4455"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.client.get("/dashboard/").status_code, 200)  # هنوز واردشده

    def test_login_page_and_redirect_to_dashboard(self):
        self.assertContains(self.client.get("/accounts/login/"), 'type="password"')
        r = self.client.post("/accounts/login/", {"username": "admin1", "password": PW})
        self.assertRedirects(r, "/dashboard/", fetch_redirect_response=False)
        self.client.logout()
        r = self.client.post("/accounts/login/", {"username": "viewer1", "password": PW})
        self.assertEqual(r["Location"], "/")


class StatsHelperTests(BaseTestCase):
    def test_traffic_series_fills_missing_days(self):
        from apps.dashboard import stats
        from apps.dashboard.models import DailyTraffic
        from django.utils import timezone

        DailyTraffic.objects.create(date=timezone.localdate(), views=5, visitors=3)
        s = stats.traffic_series(7)
        self.assertEqual(len(s), 7)
        self.assertEqual((s[-1]["views"], s[0]["views"]), (5, 0))
        sm = stats.traffic_summary(s)
        self.assertEqual(sm["total_views"], 5)
        chart = stats.line_chart(s, [("views", "v")])
        self.assertEqual(len(chart["cols"]), 7)

    def test_live_stats_never_raises(self):
        from apps.dashboard import stats

        d = stats.live_stats()
        self.assertIn("percent", d["cpu"])
        self.assertIn("warnings", stats.system_info())
