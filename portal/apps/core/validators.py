import re
from pathlib import Path
from urllib.parse import urlparse

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator, URLValidator
from django.utils.deconstruct import deconstructible

iran_mobile_validator = RegexValidator(
    regex=r"^09\d{9}$", message="شمارهٔ همراه باید به‌صورت ۰۹xxxxxxxxx و با ارقام انگلیسی باشد."
)


# ───────────────────────── بررسی محتوای واقعی فایل (نه فقط پسوند) ─────────────────────────
_MP4_ATOMS = (b"ftyp", b"moov", b"mdat", b"free", b"wide", b"skip", b"pnot")
_BAD_CONTENT = "محتوای فایل با پسوند «%(ext)s» نمی‌خواند؛ فایل خراب است یا پسوندش را عوض کرده‌اند."


def _head(f, n=4096):
    try:
        f.seek(0)
        data = f.read(n)
        f.seek(0)
        return data if isinstance(data, bytes) else None
    except Exception:  # noqa: BLE001 — اگر فایل خوانده نشد، بررسی محتوا را رد می‌کنیم نه فایل را
        return None


def _looks_ok(kind, ext, head):
    if kind == "video":
        return head[4:8] in _MP4_ATOMS if ext == "mp4" else head[:4] == b"\x1a\x45\xdf\xa3"  # webm/mkv = EBML
    if kind == "audio":
        if ext == "mp3":
            return head[:3] == b"ID3" or (len(head) > 1 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0)
        if ext == "ogg":
            return head[:4] == b"OggS"
        if ext == "wav":
            return head[:4] == b"RIFF"
        return head[4:8] in _MP4_ATOMS  # m4a
    if kind == "file":
        if ext == "pdf":
            return head.lstrip()[:5] == b"%PDF-"
        if ext in ("docx", "xlsx", "pptx", "zip"):
            return head[:2] == b"PK"
        if ext in ("doc", "xls", "ppt"):
            return head[:4] == b"\xd0\xcf\x11\xe0"
        if ext == "rar":
            return head[:4] == b"Rar!"
        if ext == "7z":
            return head[:4] == b"7z\xbc\xaf"
        if ext in ("txt", "csv"):
            return b"\x00" not in head
    return True


_MAX_GIF_FRAMES = 500
_TRUNCATED = "فایل ناقص یا خراب است (احتمالاً بارگذاری نیمه‌کاره قطع شده)؛ دوباره بارگذاری کنید."


def _tail(f, n=2048):
    try:
        f.seek(0, 2)
        size = f.tell()
        f.seek(max(0, size - n))
        data = f.read(n)
        f.seek(0)
        return data if isinstance(data, bytes) else None
    except Exception:  # noqa: BLE001
        return None


def _is_whole_zip(f):
    """ساختار zip (دایرکتوری مرکزی در انتهای فایل) سالم باشد؛ فایل بریده‌شده این را ندارد. محتوا باز نمی‌شود (ضد zip-bomb)."""
    import zipfile

    try:
        f.seek(0)
        with zipfile.ZipFile(f) as z:
            z.namelist()
        return True
    except Exception:  # noqa: BLE001
        return False
    finally:
        try:
            f.seek(0)
        except Exception:  # noqa: BLE001
            pass


def _check_image(f):
    """verify() فقط ساختار را می‌بیند و JPEG/GIF بریده را رد نمی‌کند؛ پس تصویر یک‌بار کامل رمزگشایی می‌شود (سقف حجم و پیکسل از قبل برقرار است)."""
    from PIL import Image, ImageSequence

    try:
        f.seek(0)
        with Image.open(f) as im:
            im.verify()
        f.seek(0)
        with Image.open(f) as im:
            for i, frame in enumerate(ImageSequence.Iterator(im)):
                frame.load()
                if i >= _MAX_GIF_FRAMES:
                    break
    except Exception:  # noqa: BLE001
        raise ValidationError("این فایل تصویر معتبری نیست یا خراب است.", code="invalid_image") from None
    finally:
        try:
            f.seek(0)
        except Exception:  # noqa: BLE001
            pass


def check_content(kind, ext, f):
    """تصویر کامل رمزگشایی می‌شود؛ فیلم/صوت/PDF/آفیس/آرشیو با امضای ابتدا (و برای PDF و zip، انتهای فایل) سنجیده می‌شود."""
    if kind == "image":
        _check_image(f)
        return
    head = _head(f)
    if head is None:
        return
    if not _looks_ok(kind, ext, head):
        raise ValidationError(_BAD_CONTENT, params={"ext": ext}, code="bad_content")
    if kind == "file":
        if ext == "pdf":
            tail = _tail(f)
            if tail is not None and b"%%EOF" not in tail:
                raise ValidationError(_TRUNCATED, code="truncated")
        elif ext in ("docx", "xlsx", "pptx", "zip") and not _is_whole_zip(f):
            raise ValidationError(_TRUNCATED, code="truncated")


@deconstructible
class AllowedFileType:
    """
    اعتبارسنجی پسوند و حجم بر اساس settings.UPLOAD_RULES[kind].
    قوانین در زمان اجرا خوانده می‌شوند، پس تغییر آن‌ها مایگریشن جدید نمی‌سازد.
    """

    def __init__(self, kind):
        self.kind = kind

    def __call__(self, f):
        # فایل‌های قبلاً ذخیره‌شده دوباره بررسی نمی‌شوند (و به دیسک دست نمی‌زنیم)
        if getattr(f, "_committed", False):
            return
        rules = settings.UPLOAD_RULES[self.kind]
        ext = Path(f.name).suffix.lower().lstrip(".")
        if ext not in rules["extensions"]:
            raise ValidationError(
                "پسوند «%(ext)s» مجاز نیست. پسوندهای مجاز: %(allowed)s",
                params={"ext": ext or "—", "allowed": "، ".join(rules["extensions"])},
                code="invalid_extension",
            )
        if f.size > rules["max_size_mb"] * 1024 * 1024:
            raise ValidationError(
                "حجم فایل بیشتر از %(mb)s مگابایت است.", params={"mb": rules["max_size_mb"]}, code="too_large"
            )
        check_content(self.kind, ext, f)

    def __eq__(self, other):
        return isinstance(other, AllowedFileType) and self.kind == other.kind


_SIMPLE_LINK = re.compile(r"^(mailto:[^\s]+|tel:\+?[\d\-\s]+)$")


def validate_safe_link(value):
    """فقط مسیر نسبی داخلی، #لنگر، mailto/tel یا http(s). جلوی javascript: و data: را می‌گیرد."""
    v = (value or "").strip()
    if v.startswith("/") and not v.startswith("//"):
        return
    if v.startswith("#") or _SIMPLE_LINK.match(v):
        return
    URLValidator(schemes=["http", "https"])(v)


def validate_embed_host(url):
    """ویدئو/صوت خارجی فقط از میزبان‌های مجاز settings.ALLOWED_EMBED_HOSTS."""
    host = (urlparse(url).hostname or "").lower()
    allowed = settings.ALLOWED_EMBED_HOSTS
    if not any(host == h or host.endswith("." + h) for h in allowed):
        raise ValidationError(
            "این میزبان مجاز نیست. میزبان‌های مجاز: %(hosts)s", params={"hosts": "، ".join(allowed)}
        )
