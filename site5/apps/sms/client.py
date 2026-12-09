"""
کلاینت REST سامانهٔ sms.ir (api.sms.ir/v1) بدون وابستگی خارجی.

* احراز هویت: هدر X-API-KEY
* ارسال کد: POST /v1/send/verify با {mobile, templateId, parameters:[{name, value}]}
* اعتبار:    GET  /v1/credit
خطاها همیشه به SmsIrError با پیام فارسیِ بی‌خطر تبدیل می‌شوند؛ کلید API هرگز در پیام/لاگ نمی‌آید.
"""
import json
import logging
import urllib.error
import urllib.request

logger = logging.getLogger(__name__)

API_BASE = "https://api.sms.ir/v1"  # ثابت؛ هرگز از ورودی کاربر ساخته نمی‌شود
TIMEOUT = 8


class SmsIrError(Exception):
    """پیام این استثنا برای مدیر نمایش داده می‌شود (نه برای کاربر نهایی)."""


def _request(method, path, api_key, payload=None, timeout=TIMEOUT):
    if not api_key:
        raise SmsIrError("کلید API تنظیم نشده است.")
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        API_BASE + path,
        data=body,
        method=method,
        headers={"x-api-key": api_key, "Content-Type": "application/json", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (https ثابت)
            status, raw = resp.status, resp.read(65536)
    except urllib.error.HTTPError as exc:
        status, raw = exc.code, exc.read(65536)
    except (urllib.error.URLError, TimeoutError, OSError):
        raise SmsIrError("اتصال به sms.ir برقرار نشد (شبکه یا فایروال سرور را بررسی کنید).") from None
    try:
        data = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    if status in (401, 403):
        raise SmsIrError("کلید API نامعتبر است یا دسترسی لازم را ندارد.")
    if status == 429:
        raise SmsIrError("sms.ir تعداد درخواست‌ها را محدود کرد؛ کمی بعد دوباره تلاش کنید.")
    if status != 200 or data.get("status") != 1:
        detail = str(data.get("message") or "")[:120]
        raise SmsIrError(f"sms.ir خطا برگرداند (کد {status}){': ' + detail if detail else ''}.")
    return data


def to_api_mobile(phone):
    """۰۹۱۲۳۴۵۶۷۸۹ → ۹۱۲۳۴۵۶۷۸۹ (قالب نمونه‌های رسمی sms.ir)."""
    return phone[1:] if phone.startswith("0") else phone


def send_verify(api_key, phone, template_id, param_name, code):
    _request(
        "POST", "/send/verify", api_key,
        {"mobile": to_api_mobile(phone), "templateId": int(template_id), "parameters": [{"name": param_name, "value": str(code)}]},
    )


def get_credit(api_key, timeout=TIMEOUT):
    data = _request("GET", "/credit", api_key, timeout=timeout)
    try:
        return float(data.get("data"))
    except (TypeError, ValueError):
        raise SmsIrError("پاسخ اعتبار از sms.ir قابل خواندن نبود.") from None
