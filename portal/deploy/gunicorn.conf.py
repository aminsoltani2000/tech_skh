# gunicorn -c deploy/gunicorn.conf.py config.wsgi:application
import os

bind = "127.0.0.1:8000"

# gthread: هر worker چند thread دارد؛ آپلود فیلم یا یک درخواست کند، فقط یک thread را می‌گیرد نه کل worker را.
# (با worker از نوع sync، ۳ آپلود هم‌زمان کل سایت را قفل می‌کرد.)
worker_class = "gthread"
workers = int(os.environ.get("GUNICORN_WORKERS", "3"))
threads = int(os.environ.get("GUNICORN_THREADS", "4"))
# اتصال دیتابیس هر thread جدا است (CONN_MAX_AGE): حداکثر اتصال هم‌زمان ≈ workers × threads (پیش‌فرض ۱۲).
# max_connections در PostgreSQL باید از این بیشتر باشد (پیش‌فرض ۱۰۰ کافی است).

# آپلود فیلم حجیم زمان می‌برد. در gthread این timeout روی «هیچ‌گاه جواب‌نگرفتن worker از arbiter» اثر دارد
# و یک درخواست طولانی عادی را نمی‌کشد؛ سقف زمان آپلود با timeoutهای nginx کنترل می‌شود.
timeout = 600
graceful_timeout = 30
keepalive = 5
