# gunicorn -c deploy/gunicorn.conf.py config.wsgi:application
bind = "127.0.0.1:8000"
workers = 3
timeout = 600          # آپلود فیلم حجیم و ذخیرهٔ آن زمان می‌برد؛ مقدار پیش‌فرض ۳۰ ثانیه برای این کار کم است
graceful_timeout = 30
keepalive = 5
