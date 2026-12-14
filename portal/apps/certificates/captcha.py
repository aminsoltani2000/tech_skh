"""
کپچای تصویری «فقط وقتی لازم است» برای فرم‌های دریافت گواهی.

کاربر عادی هیچ‌وقت کپچا نمی‌بیند. کد تصویری فقط در این حالت‌ها خواسته می‌شود (نشانهٔ ربات یا حدس‌زدن):
  * چند جست‌وجوی ناموفق پشت‌سرهم از همان آی‌پی؛
  * تعداد زیاد درخواست از همان آی‌پی در بازهٔ کوتاه؛
  * پر شدن فیلد مخفی تله (honeypot)، یا ارسال فرم در کمتر از ۱٫۵ ثانیه پس از باز شدن صفحه.

تصویر در لحظه با Pillow ساخته می‌شود و هیچ سرویس بیرونی لازم نیست. پاسخ فقط در نشست (سمت سرور) می‌ماند، یک‌بارمصرف است
و پس از چند دقیقه منقضی می‌شود. ارقام فارسی/عربی هم هنگام وارد کردن پذیرفته می‌شوند.
"""
import io
import random
import secrets
import time

from django.conf import settings
from django.http import HttpResponse
from django.views.decorators.cache import never_cache
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from apps.core.ratelimit import client_ip, peek

from .design import to_ascii_digits

SESSION_KEY = "cert_cap"          # {"code": "48213", "t": 1700000000}
FORM_T_KEY = "cert_form_t"        # لحظهٔ باز شدن فرم (برای تشخیص ارسال فوق‌سریع)
FLAG_KEY = "cert_cap_flag"        # نشست مشکوک شده: تا حل شدن کپچا لازم است
HONEYPOT = "website"              # نام فیلد مخفی تله؛ کاربر واقعی هرگز آن را نمی‌بیند
CODE_LEN = 5
TTL = 5 * 60
MIN_FILL_SECONDS = 1.5            # فرمی که زودتر از این پر و ارسال شود، انسانی نیست
FAILS_BEFORE_CAPTCHA = 3          # جست‌وجوی ناموفق
POSTS_BEFORE_CAPTCHA = 10         # درخواست POST در پنجرهٔ محدودیت (سقف سخت‌تر در خود view‌ها پابرجاست)
ALPHABET = "23456789"             # بدون ۰/۱ تا با O و I اشتباه نشوند

_FONT_PATH = settings.BASE_DIR / "static" / "fonts" / "certs" / "Vazirmatn-Bold.ttf"


def mark_form_opened(request):
    request.session[FORM_T_KEY] = time.time()


def _too_fast(request):
    t = request.session.get(FORM_T_KEY)
    return bool(t) and time.time() - float(t) < MIN_FILL_SECONDS


def looks_automated(request) -> bool:
    """نشانه‌های ربات در همین درخواست POST (بدون شمردن به‌عنوان تلاش ناموفق)."""
    if request.POST.get(HONEYPOT, "").strip():
        return True
    return _too_fast(request)


def required(request, fails: int, posts_scope: str) -> bool:
    """آیا همین فرم باید کپچا داشته باشد؟ `fails` = شمارش ناموفق‌ها؛ posts_scope = نام شمارندهٔ rate limit."""
    if request.session.get(FLAG_KEY):
        return True
    if fails >= FAILS_BEFORE_CAPTCHA:
        return True
    return peek(posts_scope, client_ip(request)) >= POSTS_BEFORE_CAPTCHA


def flag(request):
    request.session[FLAG_KEY] = True


def _new_code() -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(CODE_LEN))


def issue(request) -> str:
    code = _new_code()
    request.session[SESSION_KEY] = {"code": code, "t": int(time.time())}
    return code


def check(request, answer: str) -> bool:
    """یک‌بارمصرف: چه درست چه غلط، پس از بررسی پاک می‌شود (باید کد تازه گرفت)."""
    info = request.session.pop(SESSION_KEY, None)
    if not info or time.time() - info.get("t", 0) > TTL:
        return False
    given = to_ascii_digits(answer).strip().replace(" ", "")
    ok = secrets.compare_digest(given.encode("utf-8"), str(info.get("code", "")).encode("utf-8"))
    if ok:
        request.session.pop(FLAG_KEY, None)
    return ok


def _font(size):
    try:
        return ImageFont.truetype(str(_FONT_PATH), size)
    except (OSError, TypeError):
        return ImageFont.load_default()


def render(code: str) -> bytes:
    """تصویر ۱۶۰×۵۶ با ارقام کج، نویز و خط‌های مزاحم؛ برای انسان خوانا و برای OCR ساده دشوار."""
    rnd = random.SystemRandom()
    w, h = 160, 56
    img = Image.new("RGB", (w, h), (244, 248, 251))
    d = ImageDraw.Draw(img)
    for _ in range(90):
        d.point((rnd.randrange(w), rnd.randrange(h)), fill=(rnd.randrange(150, 215),) * 3)
    font = _font(34)
    step = (w - 20) / len(code)
    for i, ch in enumerate(code):
        tile = Image.new("RGBA", (44, 52), (0, 0, 0, 0))
        ImageDraw.Draw(tile).text((8, 3), ch, font=font, fill=(rnd.randrange(10, 80), rnd.randrange(50, 110), rnd.randrange(90, 150), 255))
        tile = tile.rotate(rnd.uniform(-22, 22), resample=Image.BICUBIC, expand=False)
        img.paste(tile, (int(10 + i * step - 4 + rnd.randrange(-2, 3)), rnd.randrange(-1, 4)), tile)
    for _ in range(4):
        c = (rnd.randrange(90, 170), rnd.randrange(110, 180), rnd.randrange(130, 200))
        d.line([(rnd.randrange(w // 3), rnd.randrange(h)), (rnd.randrange(w // 2, w), rnd.randrange(h))], fill=c, width=2)
    img = img.filter(ImageFilter.GaussianBlur(0.6))
    out = io.BytesIO()
    img.save(out, "PNG", optimize=True)
    return out.getvalue()


@never_cache
def image_view(request):
    """GET /certificates/captcha/ — هر بار کد تازه می‌سازد (دکمهٔ «تصویر جدید»)."""
    from apps.core.ratelimit import hit

    if not hit("certcaptcha", client_ip(request), 60, 600):
        return HttpResponse("تعداد درخواست‌ها زیاد است؛ کمی صبر کنید.", status=429)
    resp = HttpResponse(render(issue(request)), content_type="image/png")
    resp["Cache-Control"] = "no-store, private"
    resp["X-Robots-Tag"] = "noindex, nofollow"
    return resp
