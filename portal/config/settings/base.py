"""
تنظیمات پایه (مشترک همهٔ محیط‌ها).

* اسرار و مقادیر وابسته به سرور فقط از متغیر محیطی/.env خوانده می‌شود.
* هویت سایت در config/site_config.py است، نه اینجا.
"""
from pathlib import Path

import environ

from config.site_config import SITE, validate_site_config

BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env()
_env_file = BASE_DIR / ".env"
if _env_file.exists():
    environ.Env.read_env(_env_file)

# ── امنیت پایه ─────────────────────────────────────────────
SECRET_KEY = env("SECRET_KEY")  # الزامی؛ مقدار پیش‌فرض عمداً ندارد
DEBUG = env.bool("DEBUG", default=False)
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=[])
CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=[])
ADMIN_URL = env("ADMIN_URL", default="admin/")
# کلید API پیامک sms.ir (اختیاری؛ اگر پر باشد بر مقدار ذخیره‌شده در پنل برتری دارد و در دیتابیس نمی‌ماند)
SMSIR_API_KEY = env("SMSIR_API_KEY", default="")

# ── اپلیکیشن‌ها ────────────────────────────────────────────
DJANGO_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.sitemaps",
]

LOCAL_APPS = [
    "apps.accounts",
    "apps.sms",
    "apps.core",
    "apps.people",
    "apps.curriculum",
    "apps.organizations",
    "apps.educational_groups",
    "apps.news",
    "apps.teacher_resources",
    "apps.webinars",
    "apps.educational_content",
    "apps.question_bank",
    "apps.festivals",
    "apps.reports",
    "apps.contact",
    "apps.certificates",
    "apps.dashboard",
]
INSTALLED_APPS = DJANGO_APPS + LOCAL_APPS

AUTH_USER_MODEL = "accounts.User"
LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "core:home"
LOGOUT_REDIRECT_URL = "core:home"

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "apps.dashboard.middleware.TrafficMiddleware",  # آمار ترافیک (بدون ربات/داشبورد؛ هرگز صفحه را خراب نمی‌کند)
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "apps.core.context_processors.site",  # متغیر SITE در همهٔ قالب‌ها
            ],
        },
    },
]

# ── پایگاه داده ────────────────────────────────────────────
DATABASES = {
    "default": env.db("DATABASE_URL", default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}"),
}
DATABASES["default"]["CONN_MAX_AGE"] = env.int("CONN_MAX_AGE", default=60)
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ── رمز عبور و نشست ────────────────────────────────────────
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 10},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_AGE = 60 * 60 * 24 * 14
# اعتبار لینک دعوت/بازنشانی گذرواژه که مدیر برای کاربر می‌سازد (ثانیه؛ پیش‌فرض ۳ روز)
PASSWORD_RESET_TIMEOUT = env.int("PASSWORD_RESET_TIMEOUT", default=60 * 60 * 24 * 3)

# ── کش (Redis در تولید: REDIS_URL=redis://127.0.0.1:6379/1؛ در تولید الزامی است، رجوع به prod.py) ──
REDIS_URL = env("REDIS_URL", default="")
if REDIS_URL:
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.redis.RedisCache", "LOCATION": REDIS_URL}}
else:
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}

# آمار ترافیک سایت در داشبورد (صفحه‌های HTML، بدون ربات؛ آی‌پی خام ذخیره نمی‌شود)
TRAFFIC_TRACKING = env.bool("TRAFFIC_TRACKING", default=True)
TRAFFIC_RETENTION_DAYS = env.int("TRAFFIC_RETENTION_DAYS", default=400)
# شمارنده‌های ترافیک اول در Redis جمع می‌شوند و دقیقه‌ای با `manage.py flush_traffic` (cron) به دیتابیس می‌روند؛
# پیش‌فرض: روشن اگر REDIS_URL باشد. خاموش = نوشتن مستقیم در دیتابیس در هر درخواست (توسعه/تست).
TRAFFIC_BUFFER = env.bool("TRAFFIC_BUFFER", default=bool(REDIS_URL))

# دانلود پیوست‌ها: با True، Django فقط اجازه را بررسی می‌کند و خود فایل را nginx می‌فرستد (X-Accel-Redirect).
# نیازمند location داخلی PROTECTED_MEDIA_URL در nginx (deploy/nginx.conf.example). با False فایل از Django استریم می‌شود.
USE_X_ACCEL_REDIRECT = env.bool("USE_X_ACCEL_REDIRECT", default=False)
PROTECTED_MEDIA_URL = "/protected-media/"

# تعداد پراکسی معتمد (nginx = 1) برای تشخیص آی‌پی واقعی در Rate Limit؛ ۰ = فقط REMOTE_ADDR
NUM_PROXIES = env.int("NUM_PROXIES", default=0)

# ── بین‌المللی‌سازی ────────────────────────────────────────
LANGUAGE_CODE = SITE["identity"]["language_code"]
LANGUAGES = [("fa", "فارسی")]
TIME_ZONE = "Asia/Tehran"
USE_I18N = True
USE_TZ = True  # ذخیرهٔ UTC؛ نمایش به وقت تهران

# ── فایل‌های استاتیک و رسانه ───────────────────────────────
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

# سقف حجم درخواست‌ها (نگهبان عمومی؛ سقف هر نوع فایل در UPLOAD_RULES است)
DATA_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024
DATA_UPLOAD_MAX_NUMBER_FIELDS = 3000  # فرم‌های ادمین با اینلاین زیاد

# ── گواهی‌ها و تقدیرنامه‌ها ────────────────────────────────
# گواهی‌ها در لحظه ساخته می‌شوند و هیچ گواهی/تصویر/PDF/ردیف اکسلی در دیتابیس ذخیره نمی‌شود. فایل اکسل
# (قدیمی؛ از نسخهٔ پروژه‌های دائمی استفاده نمی‌شود و می‌توان حذفش کرد.) اطلاعات افراد اکنون در دیتابیس است.
CERT_TEMP_ROOT = env("CERT_TEMP_ROOT", default=str(BASE_DIR / "cache" / "certificates"))
CERT_JOB_TTL_HOURS = env.int("CERT_JOB_TTL_HOURS", default=6)
# حداکثر ردیف یک فایل اکسل (رندر هر گواهی حدود ۰٫۲ تا ۰٫۵ ثانیه CPU است)
CERT_MAX_ROWS = env.int("CERT_MAX_ROWS", default=2000)
# تعداد گواهی در هر بستهٔ دانلود گروهی (بیشتر از این در چند «قسمت» دانلود می‌شود تا درخواست طولانی نشود)
CERT_DOWNLOAD_CHUNK = env.int("CERT_DOWNLOAD_CHUNK", default=100)
# کلید امضای لینک استعلام داخل QR. خالی = SECRET_KEY. با عوض‌شدن آن، QRِ گواهی‌های چاپ‌شدهٔ قبلی نامعتبر می‌شود!
CERT_SIGNING_KEY = env("CERT_SIGNING_KEY", default="")
# نشانی پایهٔ لینک استعلام داخل QR؛ خالی = از همان دامنه‌ای که کاربر با آن وارد شده ساخته می‌شود
CERT_VERIFY_BASE_URL = env("CERT_VERIFY_BASE_URL", default="")
# «گواهی‌های من» (صفحهٔ سراسری): فرد با کد ملی یا شمارهٔ پرسنلی همهٔ گواهی‌های فعال خود را در همهٔ پروژه‌ها می‌بیند.
# شمارهٔ پرسنلی ممکن است بین دو پروژهٔ مختلف تکراری باشد؛ اگر می‌خواهید فقط با کد ملی (یکتا در کشور) جست‌وجو شود False کنید.
CERT_PORTAL_ALLOW_PERSONNEL = env.bool("CERT_PORTAL_ALLOW_PERSONNEL", default=True)
# حداکثر رندر هم‌زمانِ گواهی در هر پروسس (هر رندر هم‌زمان ≈ ۷۰ مگابایت RAM؛ نخ‌های بیشتر سرعت را بالا نمی‌برند). بقیه صف می‌کشند.
CERT_MAX_CONCURRENT_RENDERS = env.int("CERT_MAX_CONCURRENT_RENDERS", default=2)
CERT_RENDER_WAIT_SECONDS = env.int("CERT_RENDER_WAIT_SECONDS", default=60)
# کش تصویر پیش‌نمایش/بندانگشتیِ گواهی‌های صادرشده (ثانیه؛ ۰ = خاموش). با هر تغییر در متن/قالب/امضا کلید تازه ساخته می‌شود.
CERT_PREVIEW_CACHE_SECONDS = env.int("CERT_PREVIEW_CACHE_SECONDS", default=600)

# سطل زباله: موارد حذف‌شده بیش از این تعداد روز با `manage.py purge_trash` برای همیشه پاک می‌شوند
TRASH_PURGE_DAYS = env.int("TRASH_PURGE_DAYS", default=30)

# ── هویت سایت (از config/site_config.py) ───────────────────
SITE_CONFIG = SITE
validate_site_config(SITE)

# ── قوانین بارگذاری فایل (اعتبارسنجی سمت سرور؛ پسوندها بدون نقطه) ──
# هیچ فایل اجرایی/اسکریپتی/SVG مجاز نیست. بررسی با پسوند + (برای تصویر) Pillow انجام می‌شود.
UPLOAD_RULES = {
    "image": {"extensions": ["jpg", "jpeg", "png", "webp", "gif"], "max_size_mb": 5},
    "file": {
        "extensions": ["pdf", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "txt", "csv", "zip", "rar", "7z"],
        "max_size_mb": 50,
    },
    "video": {"extensions": ["mp4", "webm", "mkv"], "max_size_mb": 500},
    "audio": {"extensions": ["mp3", "ogg", "wav", "m4a"], "max_size_mb": 50},
}
# میزبان‌های مجاز برای ویدئو/صوت خارجی (جلوگیری از لینک‌های ناشناس)
ALLOWED_EMBED_HOSTS = ["aparat.com", "youtube.com", "youtu.be", "vimeo.com"]

# ── پاک‌سازی HTML متن‌های غنی (RichTextField) در برابر XSS ─
RICH_TEXT = {
    "tags": [
        "a", "abbr", "b", "blockquote", "br", "caption", "code", "div", "em", "figcaption", "figure",
        "h2", "h3", "h4", "h5", "hr", "i", "img", "li", "ol", "p", "pre", "s", "small", "span",
        "strong", "sub", "sup", "table", "tbody", "td", "tfoot", "th", "thead", "tr", "u", "ul",
    ],
    "attributes": {
        "a": ["href", "title"],
        "img": ["src", "alt", "title", "width", "height"],
        "td": ["colspan", "rowspan"],
        "th": ["colspan", "rowspan", "scope"],
        "*": ["dir", "lang"],
    },
    "url_schemes": ["http", "https", "mailto", "tel"],
}

# ── لاگ ────────────────────────────────────────────────────
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"simple": {"format": "{asctime} {levelname} {name}: {message}", "style": "{"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "simple"}},
    "root": {"handlers": ["console"], "level": "INFO"},
    "loggers": {"django.security": {"handlers": ["console"], "level": "WARNING", "propagate": False}},
}
