from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from apps.core.ratelimit import ratelimit

handler403 = "apps.core.views.errors.permission_denied"

# ورود پنل Django Admin هم مثل ورود سایت محدود شود (۱۰ تلاش در ۱۰ دقیقه برای هر آی‌پی)
admin.site.login = ratelimit("login", 10, 600)(admin.site.login)

urlpatterns = [
    # آدرس پنل از ADMIN_URL (متغیر محیطی) خوانده می‌شود تا در تولید قابل پنهان‌سازی باشد.
    path(settings.ADMIN_URL, admin.site.urls),
    path("accounts/", include("apps.accounts.urls")),
    # گواهی‌ها: پیش از dashboard/ تا مسیر اختصاصی‌اش زودتر تطبیق شود
    path("dashboard/certificates/", include("apps.certificates.dashboard_urls")),
    path("dashboard/", include("apps.dashboard.urls")),
    path("news/", include("apps.news.urls")),
    path("teacher-resources/", include("apps.teacher_resources.urls")),
    path("webinars/", include("apps.webinars.urls")),
    # ترتیب مهم است: مسیر اختصاصی گروه‌های درسی پیش از /organizations/
    path("organizations/educational-groups/", include("apps.educational_groups.urls")),
    path("organizations/", include("apps.organizations.urls")),
    path("educational-content/", include("apps.educational_content.urls")),
    path("question-bank/", include("apps.question_bank.urls")),
    path("festivals/", include("apps.festivals.urls")),
    path("reports/", include("apps.reports.urls")),
    path("contact/", include("apps.contact.urls")),
    path("certificates/", include("apps.certificates.urls")),
    path("", include("apps.core.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
