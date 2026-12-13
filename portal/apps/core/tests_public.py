from datetime import timedelta

from django.core.cache import cache
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.core.models import Attachment, AttachmentKind, PublishStatus, SlugRedirect, Tag, Visibility
from apps.core.testing import BaseTestCase, PW, pub
from apps.news.models import NewsCategory
from apps.webinars.models import WebinarParticipant


class UrlAndStatusTests(BaseTestCase):
    def test_all_public_urls_resolve_and_return_200(self):
        n, w, r, c = self.news(), self.webinar(), self.resource(), self.content()
        q, f, o = self.question(), self.festival(), self.org()
        urls = [
            "/", "/news/", n.get_absolute_url(), "/webinars/", w.get_absolute_url(), "/teacher-resources/", r.get_absolute_url(),
            "/educational-content/", c.get_absolute_url(), self.course.get_absolute_url(), self.grade.get_absolute_url(),
            "/question-bank/", q.get_absolute_url(), "/festivals/", f.get_absolute_url(), "/organizations/",
            "/organizations/secretariats/", o.get_absolute_url(), "/organizations/quality-groups/",
            "/organizations/educational-groups/", self.group_a.get_absolute_url(), self.stage.get_absolute_url(),
            "/contact/", "/accounts/login/", "/search/?q=خبر", "/robots.txt", "/sitemap.xml",
        ]
        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_url_names_are_meaningful(self):
        n = self.news(slug="ai-in-education")
        self.assertEqual(n.get_absolute_url(), "/news/ai-in-education/")
        self.assertEqual(self.group_a.get_absolute_url(), f"/organizations/educational-groups/{self.group_a.slug}/")
        self.assertEqual(self.course.get_absolute_url(), f"/educational-content/subjects/{self.stage.slug}/{self.course.slug}/")

    def test_unknown_slug_and_missing_pk_are_404(self):
        for url in ("/news/nope/", "/webinars/nope/", "/question-bank/questions/999999/", "/organizations/educational-groups/nope/"):
            self.assertEqual(self.client.get(url).status_code, 404, url)

    def test_http_methods(self):
        self.assertEqual(self.client.post("/news/").status_code, 405)
        self.assertEqual(self.client.get("/accounts/logout/").status_code, 405)  # خروج فقط POST


class VisibilityTests(BaseTestCase):
    def test_draft_scheduled_deleted_hidden(self):
        draft = self.news(1, status=PublishStatus.DRAFT, published_at=None)
        future = self.news(2, published_at=timezone.now() + timedelta(days=2))
        gone = self.news(3)
        gone.soft_delete(self.admin)
        ok = self.news(4)
        resp = self.client.get("/news/")
        self.assertContains(resp, ok.title)
        for hidden in (draft, future, gone):
            self.assertNotContains(resp, hidden.title)
            self.assertEqual(self.client.get(hidden.get_absolute_url()).status_code, 404)

    def test_members_only_news(self):
        m = self.news(1, visibility=Visibility.MEMBERS)
        self.assertEqual(self.client.get(m.get_absolute_url()).status_code, 404)
        self.login(self.viewer)
        self.assertEqual(self.client.get(m.get_absolute_url()).status_code, 200)

    def test_private_news_only_admin(self):
        p = self.news(1, visibility=Visibility.PRIVATE)
        self.login(self.viewer)
        self.assertEqual(self.client.get(p.get_absolute_url()).status_code, 404)
        self.login(self.admin)
        self.assertEqual(self.client.get(p.get_absolute_url()).status_code, 200)

    def test_reports_require_login(self):
        resp = self.client.get("/reports/")
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/accounts/login/", resp["Location"])
        self.login(self.viewer)
        self.assertEqual(self.client.get("/reports/").status_code, 200)

    def test_answers_hidden_from_anonymous(self):
        q = self.question()
        q.answer = "<p>پاسخ-محرمانه-۴۲</p>"
        q.save()
        self.assertNotContains(self.client.get(q.get_absolute_url()), "پاسخ-محرمانه-۴۲")
        self.assertNotContains(self.client.get(q.get_absolute_url()), "گزینهٔ صحیح")
        self.login(self.viewer)
        self.assertContains(self.client.get(q.get_absolute_url()), "پاسخ-محرمانه-۴۲")

    def test_join_link_only_for_members_near_start(self):
        w = self.webinar(0, join_url="https://meet.example.ir/room1")
        w.starts_at = timezone.now() + timedelta(minutes=10)
        w.ends_at = w.starts_at + timedelta(hours=1)
        w.save()
        self.assertNotContains(self.client.get(w.get_absolute_url()), "meet.example.ir")
        self.login(self.viewer)
        self.assertContains(self.client.get(w.get_absolute_url()), "meet.example.ir")


class ListBehaviourTests(BaseTestCase):
    def test_invalid_page_and_filters_do_not_crash(self):
        self.news()
        for qs in ("?page=abc", "?page=-5", "?page=99999", "?category=zzz", "?priority=evil", "?sort=-password",
                   "?date_from=not-a-date", "?q=" + "x" * 500, "?q=%00", "?sort=popular;DROP"):
            with self.subTest(qs=qs):
                self.assertEqual(self.client.get("/news/" + qs).status_code, 200)

    def test_sort_is_whitelisted(self):
        a, b = self.news(1, view_count=5), self.news(2, view_count=50)
        resp = self.client.get("/news/?sort=popular")
        self.assertEqual(list(resp.context["items"])[0].pk, b.pk)
        resp = self.client.get("/news/?sort=title")  # مجاز نیست → پیش‌فرض
        self.assertEqual(resp.status_code, 200)

    def test_pagination_preserves_filters_and_is_stable(self):
        cat = NewsCategory.objects.create(name="اطلاعیه")
        for i in range(15):
            self.news(i, category=cat)
        resp = self.client.get(f"/news/?category={cat.slug}")
        self.assertEqual(len(resp.context["items"]), 12)
        self.assertContains(resp, f"category={cat.slug}")
        self.assertContains(resp, "page=2")
        p1 = [n.pk for n in self.client.get("/news/").context["items"]]
        p2 = [n.pk for n in self.client.get("/news/?page=2").context["items"]]
        self.assertFalse(set(p1) & set(p2))

    def test_search_and_filtered_pages_are_noindex(self):
        self.news(1, title="شیمی سبز")
        resp = self.client.get("/news/?q=شیمی")
        self.assertContains(resp, "شیمی سبز")
        self.assertContains(resp, 'content="noindex, follow"')
        self.assertNotContains(self.client.get("/news/"), "noindex")

    def test_canonical_present(self):
        self.assertContains(self.client.get("/news/"), 'rel="canonical"')

    def test_webinar_phase_filter_and_instructor_search(self):
        p = self.person(1)
        w = self.webinar(1)
        WebinarParticipant.objects.create(webinar=w, person=p)
        self.assertContains(self.client.get("/webinars/?phase=upcoming"), w.title)
        self.assertNotContains(self.client.get("/webinars/?phase=finished"), w.title)
        self.assertContains(self.client.get(f"/webinars/?q={p.last_name}"), w.title)

    def test_festival_phase_filter(self):
        f = self.festival(1)
        self.assertContains(self.client.get("/festivals/?phase=open"), f.title)


class SlugRedirectTests(BaseTestCase):
    def test_changed_slug_redirects_301(self):
        n = self.news(1, slug="old-slug")
        n.slug = "new-slug"
        n.save()
        resp = self.client.get("/news/old-slug/")
        self.assertEqual(resp.status_code, 301)
        self.assertEqual(resp["Location"], "/news/new-slug/")
        self.assertEqual(self.client.get("/news/new-slug/").status_code, 200)

    def test_old_slug_of_hidden_object_is_404_not_redirect(self):
        n = self.news(1, slug="a-slug")
        n.slug = "b-slug"
        n.status = PublishStatus.DRAFT
        n.save()
        self.assertEqual(self.client.get("/news/a-slug/").status_code, 404)

    def test_reverting_slug_clears_redirect(self):
        n = self.news(1, slug="one")
        n.slug = "two"
        n.save()
        n.slug = "one"
        n.save()
        self.assertFalse(SlugRedirect.objects.filter(old_slug="one").exists())


class QueryCountTests(BaseTestCase):
    """تعداد Query نباید با تعداد رکوردها رشد کند (ضد N+1)."""

    def count(self, url, user=None):
        self.login(user or self.viewer)
        cache.clear()
        self.client.get(url)  # گرم‌کردن (ContentType و ...)
        cache.clear()
        with CaptureQueriesContext(connection) as ctx:
            resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200, url)
        return len(ctx)

    def assert_constant(self, url, make, small=3, big=12, user=None):
        for i in range(small):
            make(i)
        a = self.count(url, user)
        for i in range(small, big):
            make(i)
        b = self.count(url, user)
        self.assertEqual(a, b, f"N+1 در {url}: {a} → {b}")

    def decorate(self, obj, i):
        obj.author = self.person(f"a{i}")
        obj.save()
        obj.tags.add(Tag.objects.get_or_create(name=f"t{i}")[0])
        Attachment.objects.create(content_object=obj, kind=AttachmentKind.LINK, external_url="https://a.example.ir/x", title="l")
        return obj

    def test_news_list(self):
        cat = NewsCategory.objects.create(name="ک")
        self.assert_constant("/news/", lambda i: self.decorate(self.news(i, category=cat), i))

    def test_resource_list(self):
        self.assert_constant("/teacher-resources/", lambda i: self.decorate(self.resource(i), i))

    def test_webinar_list(self):
        def make(i):
            w = self.decorate(self.webinar(i), i)
            WebinarParticipant.objects.create(webinar=w, person=self.person(f"w{i}"))
        self.assert_constant("/webinars/", make)

    def test_content_list_and_subject_page(self):
        self.assert_constant("/educational-content/", lambda i: self.decorate(self.content(i), i))
        self.assert_constant(self.course.get_absolute_url(), lambda i: self.content(i + 100))

    def test_question_list(self):
        self.assert_constant("/question-bank/", lambda i: self.question(i))

    def test_festival_list_and_detail(self):
        def make(i):
            f = self.decorate(self.festival(i), i)
            from apps.festivals.models import FestivalResult
            FestivalResult.objects.create(festival=f, title="r", is_published=True)
        self.assert_constant("/festivals/", make)

    def test_group_list(self):
        from apps.educational_groups.models import Group, GroupMember
        from apps.people.models import Person

        def make(i):
            g = Group.objects.create(name=f"گ{i}", stage=self.stage, **pub())
            GroupMember.objects.create(group=g, person=self.person(f"m{i}"), role="head")
            GroupMember.objects.create(group=g, person=self.person(f"n{i}"))
        self.assert_constant("/organizations/educational-groups/", make)

    def test_group_detail_members(self):
        from apps.educational_groups.models import GroupMember
        self.news(1).groups.add(self.group_a)
        def make(i):
            GroupMember.objects.create(group=self.group_a, person=self.person(f"x{i}"))
        self.assert_constant(self.group_a.get_absolute_url(), make)

    def test_webinar_detail_participants_and_attachments(self):
        w = self.webinar(1)
        n = [0]
        def make(i):
            WebinarParticipant.objects.create(webinar=w, person=self.person(f"p{i}"), role="guest")
            Attachment.objects.create(content_object=w, kind=AttachmentKind.LINK, external_url="https://a.example.ir/%d" % i)
        self.assert_constant(w.get_absolute_url(), make)

    def test_organization_list_and_detail(self):
        self.assert_constant("/organizations/secretariats/", lambda i: self.org(i))
        o = self.org(99)
        self.assert_constant(o.get_absolute_url(), lambda i: self.news(i).organizations.add(o))

    def test_home(self):
        self.assert_constant("/", lambda i: self.decorate(self.news(i, is_featured=True), i))


class CachingTests(BaseTestCase):
    def test_anonymous_list_cached_and_invalidated_on_change(self):
        n = self.news(1)
        self.client.get("/news/")
        with CaptureQueriesContext(connection) as ctx:
            self.client.get("/news/")
        self.assertEqual(len(ctx), 0)  # از کش
        n.title = "عنوان-تازه"
        with self.captureOnCommitCallbacks(execute=True):
            n.save()  # ابطال خودکار (on_commit)
        self.assertContains(self.client.get("/news/"), "عنوان-تازه")

    def test_logged_in_users_never_get_shared_cache(self):
        m = self.news(1, visibility=Visibility.MEMBERS)
        self.client.get("/news/")  # ناشناس: کش می‌شود (بدون خبر اعضا)
        self.login(self.viewer)
        self.assertContains(self.client.get("/news/"), m.title)


class ViewCounterTests(BaseTestCase):
    def test_counts_once_per_ip_and_skips_bots(self):
        n = self.news(1)
        for _ in range(3):
            self.client.get(n.get_absolute_url())
        n.refresh_from_db()
        self.assertEqual(n.view_count, 1)
        self.client.get(n.get_absolute_url(), HTTP_USER_AGENT="Googlebot/2.1", REMOTE_ADDR="9.9.9.9")
        n.refresh_from_db()
        self.assertEqual(n.view_count, 1)
        self.client.get(n.get_absolute_url(), REMOTE_ADDR="8.8.8.8")
        n.refresh_from_db()
        self.assertEqual(n.view_count, 2)


class DownloadTests(BaseTestCase):
    def _att(self, parent, **kw):
        from django.core.files.base import ContentFile
        a = Attachment(content_object=parent, kind=AttachmentKind.FILE, title="f", **kw)
        a.file.save("x.pdf", ContentFile(b"%PDF-1.4 test"), save=False)
        a.save()
        return a

    def test_public_file_downloads_and_counts(self):
        a = self._att(self.news(1))
        resp = self.client.get(f"/files/{a.pk}/")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("attachment", resp["Content-Disposition"])
        a.refresh_from_db()
        self.assertEqual(a.download_count, 1)

    def test_members_only_file_blocked_for_anonymous(self):
        a = self._att(self.news(1, visibility=Visibility.MEMBERS))
        self.assertEqual(self.client.get(f"/files/{a.pk}/").status_code, 404)
        self.login(self.viewer)
        self.assertEqual(self.client.get(f"/files/{a.pk}/").status_code, 200)

    def test_draft_parent_file_blocked(self):
        a = self._att(self.news(1, status=PublishStatus.DRAFT))
        self.assertEqual(self.client.get(f"/files/{a.pk}/").status_code, 404)

    def test_non_public_attachment_blocked(self):
        a = self._att(self.news(1), is_public=False)
        self.assertEqual(self.client.get(f"/files/{a.pk}/").status_code, 404)


class SitemapTests(BaseTestCase):
    def test_only_public_published(self):
        pub_n = self.news(1)
        mem = self.news(2, visibility=Visibility.MEMBERS)
        draft = self.news(3, status=PublishStatus.DRAFT, published_at=None)
        xml = self.client.get("/sitemap.xml").content.decode()
        self.assertIn(pub_n.get_absolute_url(), xml)
        self.assertNotIn(mem.slug, xml)
        self.assertNotIn(draft.slug, xml)
        self.assertNotIn("/dashboard/", xml)


class SecurityHeaderAndXssTests(BaseTestCase):
    def test_rich_body_is_sanitized_on_detail_page(self):
        n = self.news(1, body='<p>ok</p><script>alert(1)</script><img src=x onerror=alert(2)>')
        html = self.client.get(n.get_absolute_url()).content.decode()
        self.assertNotIn("<script>alert(1)", html)
        self.assertNotIn("onerror", html)

    def test_title_is_escaped(self):
        n = self.news(1, title='<b onmouseover=x>hack</b>')
        html = self.client.get("/news/").content.decode()
        self.assertNotIn("<b onmouseover", html)

    def test_search_term_is_escaped(self):
        html = self.client.get('/news/?q=<script>alert(1)</script>').content.decode()
        self.assertNotIn("<script>alert(1)", html)


class HomePageDesignTests(BaseTestCase):
    def test_home_structure_and_assets(self):
        self.news(1, is_featured=True)
        html = self.client.get("/").content.decode()
        for marker in ('class="skip"', 'id="main-nav"', 'class="hero"', "دسترسی سریع", "آخرین اخبار", "وبینارهای پیش‌رو", 'rel="canonical"', 'lang="fa"', 'dir="rtl"'):
            self.assertIn(marker, html)
        for url in ("/static/css/site.css", "/static/js/site.js", "/static/fonts/Vazirmatn.woff2", "/static/img/emblem.webp", "/static/img/emblem.png"):
            self.assertIn(url, html)

    def test_static_files_exist(self):
        from django.contrib.staticfiles import finders
        for path in ("css/site.css", "js/site.js", "fonts/Vazirmatn.woff2", "fonts/OFL.txt", "img/logo.svg", "img/favicon.svg", "img/emblem.webp", "img/emblem.png"):
            self.assertTrue(finders.find(path), path)

    def test_home_with_no_content_still_renders_fallbacks(self):
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "hero-fallback")
        self.assertContains(resp, "هنوز خبری منتشر نشده است")

    def test_live_webinar_shown_and_featured_not_duplicated_in_latest(self):
        from datetime import timedelta
        from django.utils import timezone
        now = timezone.now()
        live = self.webinar(1)
        live.starts_at, live.ends_at = now - timedelta(minutes=10), now + timedelta(hours=1)
        live.save()
        canceled = self.webinar(2, is_canceled=True)
        feat = self.news(1, is_featured=True)
        resp = self.client.get("/")
        self.assertContains(resp, live.title)
        self.assertContains(resp, "در حال برگزاری")
        self.assertNotContains(resp, canceled.title)
        self.assertNotIn(feat, resp.context["latest_news"])
        self.assertIn(feat, resp.context["featured_news"])

    def test_nav_marks_current_page(self):
        from apps.core.models import Menu, MenuItem
        m = Menu.objects.create(key="main", name="m")
        MenuItem.objects.create(menu=m, title="اخبار", url="/news/")
        self.assertContains(self.client.get("/news/"), 'aria-current="page"')
        self.assertNotContains(self.client.get("/"), 'aria-current="page"')

    def test_jalali_filters(self):
        from datetime import datetime, timezone as tz
        from apps.core.templatetags.core_tags import jday, jmonth, jtime
        d = datetime(2026, 12, 4, 10, 30, tzinfo=tz.utc)
        self.assertEqual(jday(d), "۱۳")
        self.assertEqual(jmonth(d), "آذر")
        self.assertTrue(jtime(d).startswith("۱"))


class AboutAndPagesTests(BaseTestCase):
    def test_about_falls_back_to_config_without_page(self):
        resp = self.client.get("/about/")
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "حوزه‌های فعالیت")
        self.assertContains(resp, "پورتال در یک نگاه")

    def test_about_uses_editable_static_page(self):
        from apps.core.models import StaticPage
        StaticPage.objects.create(slug="about", title="درباره ما", lead="معرفی-ویژه-۱۲۳", body="<p>متن-بدنه-۴۵۶</p><script>x</script>", **pub())
        html = self.client.get("/about/").content.decode()
        self.assertIn("معرفی-ویژه-۱۲۳", html)
        self.assertIn("متن-بدنه-۴۵۶", html)
        self.assertNotIn("<script>x", html)

    def test_draft_about_page_is_not_shown(self):
        from apps.core.models import StaticPage
        StaticPage.objects.create(slug="about", title="x", lead="پیش‌نویس-مخفی", status=PublishStatus.DRAFT)
        self.assertNotContains(self.client.get("/about/"), "پیش‌نویس-مخفی")

    def test_generic_static_page_and_404s(self):
        from apps.core.models import StaticPage
        StaticPage.objects.create(slug="rules", title="قوانین", body="<p>متن</p>", **pub())
        StaticPage.objects.create(slug="secret", title="s", visibility=Visibility.MEMBERS, **pub())
        self.assertEqual(self.client.get("/pages/rules/").status_code, 200)
        self.assertEqual(self.client.get("/pages/secret/").status_code, 404)   # فقط اعضا
        self.assertEqual(self.client.get("/pages/about/").status_code, 404)    # about فقط /about/
        self.assertEqual(self.client.get("/pages/nope/").status_code, 404)
        self.login(self.viewer)
        self.assertEqual(self.client.get("/pages/secret/").status_code, 200)

    def test_about_in_sitemap_urls_and_menu_path(self):
        from apps.core.models import StaticPage
        p = StaticPage.objects.create(slug="about", title="درباره ما", **pub())
        self.assertEqual(p.get_absolute_url(), "/about/")

    def test_admin_only_dashboard_module_for_pages(self):
        self.login(self.author1)
        self.assertEqual(self.client.get("/dashboard/pages/").status_code, 403)
        self.login(self.admin)
        self.assertEqual(self.client.get("/dashboard/pages/").status_code, 200)
        resp = self.client.post("/dashboard/pages/create/", {
            "title": "قوانین استفاده", "slug": "terms", "lead": "", "body": "<p>x</p><script>1</script>",
            "meta_description": "", "status": "published", "visibility": "public"})
        self.assertEqual(resp.status_code, 302)
        from apps.core.models import StaticPage
        page = StaticPage.objects.get(slug="terms")
        self.assertNotIn("script", page.body)
        self.assertEqual(self.client.get("/pages/terms/").status_code, 200)

    def test_about_query_count_constant(self):
        cache_clear = __import__("django.core.cache", fromlist=["cache"]).cache.clear
        self.login(self.viewer)
        cache_clear(); self.client.get("/about/"); cache_clear()
        with CaptureQueriesContext(connection) as a:
            self.client.get("/about/")
        for i in range(10):
            self.news(i); self.webinar(i)
        cache_clear()
        with CaptureQueriesContext(connection) as b:
            self.client.get("/about/")
        self.assertEqual(len(a), len(b))


class ContactPageTests(BaseTestCase):
    def test_contact_page_renders_fit_layout_and_info(self):
        resp = self.client.get("/contact/")
        self.assertContains(resp, 'class="fit"')
        self.assertContains(resp, "contact__form")
        self.assertContains(resp, "contact__info")
        self.assertContains(resp, 'name="website"')          # honeypot
        self.assertContains(resp, "footer-compact")
        self.assertNotContains(resp, "site-footer")          # فوتر بزرگ در صفحهٔ بدون اسکرول نیست

    def test_errors_shown_inline_not_500(self):
        resp = self.client.post("/contact/", {"full_name": "", "subject": "", "message": "", "email": "bad", "phone": "12"})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "errorlist")

    def test_thanks_page_is_fit(self):
        self.assertContains(self.client.get("/contact/thanks/"), 'class="fit"')


class GlassCarouselTests(BaseTestCase):
    def test_every_live_or_upcoming_webinar_becomes_a_slide(self):
        from datetime import timedelta
        from django.utils import timezone
        for i in range(3):
            self.webinar(i)
        past = self.webinar(9)
        past.starts_at = timezone.now() - timedelta(days=3); past.ends_at = past.starts_at + timedelta(hours=1); past.save()
        resp = self.client.get("/")
        html = resp.content.decode()
        import re
        self.assertEqual(len(re.findall(r'class="cf-slide"', html)), 3)
        self.assertNotContains(resp, past.title)
        self.assertIn("data-prev", html); self.assertIn("data-next", html); self.assertIn("data-pause", html)
        self.assertIn('role="region"', html)

    def test_single_webinar_still_renders(self):
        self.webinar(1)
        resp = self.client.get("/")
        import re
        self.assertEqual(len(re.findall(r'class="cf-slide"', resp.content.decode())), 1)

    def test_empty_state(self):
        self.assertContains(self.client.get("/"), "وبینار پیش‌رویی اعلام نشده است")
