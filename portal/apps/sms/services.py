"""منطق ورود با کد پیامکی: ساخت کد، محدودیت‌ها، راستی‌آزمایی، اعتبار پنل."""
import hashlib
import hmac
import logging
import math
import re
import secrets
import time
from datetime import timedelta

from django.conf import settings
from django.core.cache import cache
from django.db.models import F
from django.utils import timezone

from apps.accounts.models import User
from apps.core.ratelimit import hit

from . import client
from .models import LoginCode, SmsSettings

logger = logging.getLogger(__name__)

CODE_LENGTH = 6
CODE_TTL = 120            # ثانیه؛ عمر هر کد
RESEND_COOLDOWN = 60      # ثانیه؛ فاصلهٔ دو درخواست برای یک شماره
MAX_REQUESTS_PER_HOUR = 5  # درخواست کد برای هر شماره
MAX_ATTEMPTS = 5          # حدس نادرست برای هر کد

_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def to_ascii_digits(value):
    return (value or "").translate(_DIGITS)


def normalize_phone(raw):
    """هر قالب رایج (فارسی/عربی، +98، 0098، بدون صفر) → ۰۹xxxxxxxxx یا None."""
    s = re.sub(r"[\s\-()\u200c]", "", to_ascii_digits(raw))
    if s.startswith("+98"):
        s = "0" + s[3:]
    elif s.startswith("0098"):
        s = "0" + s[4:]
    elif s.startswith("98") and len(s) == 12:
        s = "0" + s[2:]
    elif len(s) == 10 and s.startswith("9"):
        s = "0" + s
    return s if re.fullmatch(r"09\d{9}", s) else None


def mask_phone(phone):
    return f"{phone[:4]}***{phone[-4:]}" if phone and len(phone) == 11 else ""


def _hash(phone, code):
    return hmac.new(settings.SECRET_KEY.encode(), f"sms-login:{phone}:{code}".encode(), hashlib.sha256).hexdigest()


SENT_KEY = "sms:sent:{}"


def cooldown_remaining(phone):
    """ثانیه‌های باقی‌مانده تا مجاز شدن «ارسال مجدد» (۰ = مجاز). برای هر شماره‌ای یکسان محاسبه می‌شود."""
    ts = cache.get(SENT_KEY.format(phone))
    if ts is None:
        return 0
    return max(0, math.ceil(RESEND_COOLDOWN - (time.time() - ts)))


def sms_login_enabled():
    try:
        return SmsSettings.load().is_ready
    except Exception:  # noqa: BLE001  (مثلاً پیش از migrate؛ صفحهٔ ورود نباید بشکند)
        return False


def user_allowed(cfg, user):
    """
    ورود با پیامک مجاز است برای:
      * هر کاربری که «گذرواژه ندارد» (مدیر هنگام ساخت حساب گذرواژه نداده و فقط شمارهٔ همراه ثبت کرده)؛
      * کاربر بدون دسترسی داشبورد؛
      * کاربر پنل که گذرواژه هم دارد، فقط اگر مدیر در تنظیمات پیامک اجازه داده باشد.
    """
    if not (user and user.is_active):
        return False
    return bool(cfg.allow_staff_roles or not user.has_dashboard_access or not user.has_usable_password())


def request_code(phone):
    """
    → "sent" | "cooldown" | "limited" | "disabled" | "error"
    برای شمارهٔ ناشناس هم «sent» برمی‌گردد و چیزی ارسال نمی‌شود (جلوگیری از کشف شمارهٔ کاربران).
    """
    cfg = SmsSettings.load()
    if not cfg.is_ready:
        return "disabled"
    if not hit("sms_cd", phone, 1, RESEND_COOLDOWN):
        return "cooldown"
    if not hit("sms_hr", phone, MAX_REQUESTS_PER_HOUR, 3600):
        return "limited"
    cache.set(SENT_KEY.format(phone), time.time(), RESEND_COOLDOWN)  # شروع شمارش معکوس (حتی برای شمارهٔ ناشناس)

    LoginCode.objects.filter(created_at__lt=timezone.now() - timedelta(days=1)).delete()

    user = User.objects.filter(phone=phone, is_active=True).first()
    if not user_allowed(cfg, user):
        return "sent"

    code = "".join(secrets.choice("0123456789") for _ in range(CODE_LENGTH))
    LoginCode.objects.filter(phone=phone, consumed=False).update(consumed=True)
    obj = LoginCode.objects.create(
        phone=phone, code_hash=_hash(phone, code), expires_at=timezone.now() + timedelta(seconds=CODE_TTL)
    )
    try:
        client.send_verify(cfg.effective_api_key, phone, cfg.template_id, cfg.code_param, code)
    except client.SmsIrError as exc:
        logger.warning("sms.ir send failed: %s", exc)
        obj.delete()
        cache.delete(f"rl:sms_cd:{phone}")  # کاربر نباید به‌خاطر خرابی ارسال منتظر بماند
        cache.delete(SENT_KEY.format(phone))
        return "error"
    return "sent"


def verify_code(phone, code):
    """→ (user | None, reason) ؛ reason ∈ ok | invalid | locked"""
    code = re.sub(r"\s", "", to_ascii_digits(code))
    cfg = SmsSettings.load()
    obj = (
        LoginCode.objects.filter(phone=phone, consumed=False, expires_at__gt=timezone.now())
        .order_by("-created_at").first()
    )
    if not obj:
        return None, "invalid"
    # شمارش اتمیک: حتی درخواست‌های هم‌زمان از سقف تلاش رد نمی‌شوند
    if not LoginCode.objects.filter(pk=obj.pk, consumed=False, attempts__lt=MAX_ATTEMPTS).update(attempts=F("attempts") + 1):
        return None, "locked"
    if not hmac.compare_digest(obj.code_hash, _hash(phone, code)):
        return None, "invalid"
    if not LoginCode.objects.filter(pk=obj.pk, consumed=False).update(consumed=True):
        return None, "invalid"  # همین کد هم‌زمان مصرف شد
    user = User.objects.filter(phone=phone, is_active=True).first()
    if not user_allowed(cfg, user):
        return None, "invalid"
    return user, "ok"


# ───────────────────────── اعتبار پنل ─────────────────────────
CREDIT_KEY = "sms:credit"


def credit_info(cfg=None, force=False, timeout=client.TIMEOUT):
    """{'ok': bool, 'value': float|None, 'error': str}؛ ۶۰ ثانیه کش (خطا ۳۰ ثانیه) تا پنل کند نشود."""
    cfg = cfg or SmsSettings.load()
    if not cfg.effective_api_key:
        return {"ok": False, "value": None, "error": "کلید API تنظیم نشده است."}
    if not force:
        cached = cache.get(CREDIT_KEY)
        if cached is not None:
            return cached
    try:
        info = {"ok": True, "value": client.get_credit(cfg.effective_api_key, timeout=timeout), "error": ""}
        cache.set(CREDIT_KEY, info, 60)
    except client.SmsIrError as exc:
        info = {"ok": False, "value": None, "error": str(exc)}
        cache.set(CREDIT_KEY, info, 30)
    return info
