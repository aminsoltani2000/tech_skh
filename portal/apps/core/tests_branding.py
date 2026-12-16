"""برندینگ: عنوان تب، فاوآیکون‌ها، تصویر اشتراک‌گذاری و تصویر پیش‌فرض پوشش."""
import re
import xml.dom.minidom
from unittest import mock

from django.conf import settings
from django.contrib.staticfiles import finders
from django.urls import reverse
from PIL import Image

from apps.core.testing import BaseTestCase

SITE_NAME = "سامانه اداره تکنولوژی و گروه‌های آموزشی"
def pages():
    """صفحهٔ اصلی، ورود با رمز، ورود با پیامک (آدرس‌ها از reverse تا تست روی ۴۰۴ تصادفی رد نشود)."""
    return ("/", reverse("accounts:login"), reverse("accounts:sms_login"))


def title_of(html):
    return re.search(r"<title>(.*?)</title>", html, re.S).group(1).strip()


def static_file(path):
    found = finders.find(path)
    assert found, f"فایل static پیدا نشد: {path}"
    return found


class TabTitleTests(BaseTestCase):
    def test_site_name_and_suffix_in_config(self):
        self.assertEqual(settings.SITE_CONFIG["identity"]["name"], SITE_NAME)
        self.assertEqual(settings.SITE_CONFIG["seo"]["title_suffix"], f" | {SITE_NAME}")

    def test_home_tab_title_is_site_name(self):
        self.assertEqual(title_of(self.client.get("/").content.decode()), SITE_NAME)

    def test_inner_page_tab_title_ends_with_site_name(self):
        n = self.news(1, title="خبر آزمایشی")
        title = title_of(self.client.get(n.get_absolute_url()).content.decode())
        self.assertTrue(title.startswith("خبر آزمایشی"), title)
        self.assertTrue(title.endswith(f" | {SITE_NAME}"), title)

    def test_old_wordings_are_gone_from_tab_title(self):
        title = title_of(self.client.get("/").content.decode())
        self.assertNotIn("پورتال", title)


class FaviconTests(BaseTestCase):
    @mock.patch("apps.sms.services.sms_login_enabled", return_value=True)  # صفحهٔ پیامک وقتی غیرفعال است ۴۰۴ می‌دهد
    def test_every_layout_uses_the_same_favicon_links(self, _enabled):
        for url in pages():
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200, url)
            html = resp.content.decode()
            for icon in ("img/favicon.ico", "img/favicon-adaptive.svg", "img/favicon-192.png", "img/apple-touch-icon.png"):
                self.assertIn(f"/static/{icon}", html, f"{icon} در {url}")
            self.assertNotIn("favicon.svg", html, url)  # آیکون قدیمی دیگر لینک نشود

    def test_dashboard_layout_has_favicon_too(self):
        self.login(self.admin)
        html = self.client.get("/dashboard/").content.decode()
        self.assertIn("/static/img/favicon-adaptive.svg", html)

    def test_ico_has_standard_sizes(self):
        ico = Image.open(static_file("img/favicon.ico"))
        self.assertEqual(ico.format, "ICO")
        self.assertTrue({(16, 16), (32, 32), (48, 48)} <= set(ico.info["sizes"]), ico.info["sizes"])

    def test_png_icons_have_declared_sizes_and_are_not_empty(self):
        for name, size in (("favicon-32.png", 32), ("favicon-48.png", 48), ("favicon-192.png", 192), ("apple-touch-icon.png", 180)):
            im = Image.open(static_file(f"img/{name}")).convert("RGBA")
            self.assertEqual(im.size, (size, size), name)
            dark = sum(1 for p in im.getdata() if p[3] and sum(p[:3]) < 120)
            self.assertGreater(dark, size * size * 0.05, f"نشانِ سیاه در {name} دیده نمی‌شود")

    def test_adaptive_svg_is_valid_and_switches_color_in_dark_mode(self):
        path = static_file("img/favicon-adaptive.svg")
        doc = xml.dom.minidom.parse(path)  # XML نامعتبر خطا می‌دهد
        self.assertEqual(doc.documentElement.tagName, "svg")
        raw = open(path, encoding="utf-8").read()
        self.assertIn("prefers-color-scheme: dark", raw)
        self.assertIn("invert(1)", raw)
        self.assertIn("data:image/png;base64,", raw)
        self.assertNotIn("http://", raw.replace("http://www.w3.org", ""))  # بدون منبع بیرونی

    def test_legacy_favicon_svg_still_exists_for_config(self):
        self.assertTrue(finders.find(settings.SITE_CONFIG["assets"]["favicon"]))


class ShareAndCoverImageTests(BaseTestCase):
    def test_og_image_is_light_enough_for_messengers(self):
        path = static_file(settings.SITE_CONFIG["assets"]["og_image"])
        import os
        self.assertLess(os.path.getsize(path), 300_000)
        im = Image.open(path)
        self.assertEqual(im.format, "JPEG")
        self.assertGreaterEqual(min(im.size), 600)

    def test_og_image_is_in_page_head(self):
        html = self.client.get("/").content.decode()
        self.assertRegex(html, r'<meta property="og:image" content="http[^"]+/static/img/og-image\.jpg')

    def test_default_cover_exists_with_card_ratio(self):
        im = Image.open(static_file(settings.SITE_CONFIG["assets"]["default_cover"]))
        self.assertEqual(im.format, "WEBP")
        self.assertEqual(im.size, (1200, 750))  # هم‌نسبت با width/height کارت‌ها

    def test_card_without_cover_shows_placeholder_not_broken_image(self):
        self.news(1, title="بدون تصویر")
        html = self.client.get("/news/").content.decode()
        self.assertIn("post__ph", html)
        self.assertNotRegex(html, r'<img src=""')
