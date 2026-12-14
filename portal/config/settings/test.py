"""
تنظیمات تست‌های همزمانی (چندنخی).

دیتابیس SQLite تست به‌صورت پیش‌فرض داخل حافظه است و با چند نخ «table is locked» می‌دهد؛ اینجا روی فایل می‌رود
و تراکنش‌ها «IMMEDIATE» شروع می‌شوند تا نوشتن همزمان به‌جای خطا، صف بکشد (رفتار نزدیک‌تر به Postgres).
اجرا:  python manage.py test apps.core.tests_upload_concurrency --settings=config.settings.test
با Postgres (DATABASE_URL) این تنظیمات دست‌نخورده می‌ماند؛ و تست‌های رقابتی معتبرترند.
"""
import tempfile
from pathlib import Path

from .dev import *  # noqa: F401,F403
from .dev import DATABASES

_db = DATABASES["default"]
if _db["ENGINE"].endswith("sqlite3"):
    _db["TEST"] = {"NAME": str(Path(tempfile.gettempdir()) / "site_concurrency_test.sqlite3")}
    _db.setdefault("OPTIONS", {}).update({"timeout": 30, "transaction_mode": "IMMEDIATE"})
