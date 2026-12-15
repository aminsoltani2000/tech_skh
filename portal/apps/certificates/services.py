"""
منطق گواهی‌ها.

* «پروژه» (CertProject) و افراد آن (Participant) در دیتابیس دائمی‌اند. Job نمای محاسباتی روی یک پروژه است
  (تطبیق ستون، بررسی ردیف‌ها، شماره‌گذاری، موانع صدور).
* هنگام فعال‌سازی برای هر فرد سالمِ پروژه یک «شناسنامهٔ گواهی» (Certificate: شماره + شمارهٔ نامه + شناسهٔ تصادفی استعلام + وضعیت) ثبت می‌شود.
* شمارهٔ گواهی کاملاً خودکار است: «پیشوند سال شمسی» (CERT-1405-) + عدد ترتیبی ۰۰۰۱، ۰۰۰۲، …؛ شمارنده فقط بالا می‌رود.
* شمارهٔ نامه = «شماره» یا «شماره/سریال»؛ سریال می‌تواند برای هر گواهی یکی زیاد شود (۲۱، ۲۲، …) و هنگام فعال‌سازی ثبت می‌شود.
* تصویر/PDF هر فرد هرگز ذخیره نمی‌شود؛ در لحظهٔ درخواست از روی اطلاعات و قالب ذخیره‌شده رندر می‌شود.
* QR به /certificates/verify/<شناسهٔ تصادفی>/ می‌رود و وضعیت (معتبر/باطل) از دیتابیس خوانده می‌شود.
  لینک‌های امضاشدهٔ قدیمی (HMAC) برای گواهی‌های چاپ‌شدهٔ پیشین همچنان تأیید می‌شوند.
"""
import base64
import hashlib
import hmac
import io
import json
import logging
import os
import re
import tempfile
import threading
import zipfile
from collections import Counter, OrderedDict
from dataclasses import dataclass, field

from django.conf import settings
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.db.models import Max, Q
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from apps.core.jalali import gregorian_to_jalali, to_persian_digits

from . import excel, rendering
from .design import BUILTIN_VARIABLES, design_variables, external_variables, norm_name, to_ascii_digits
from .fonts import make_resolver
from .models import (Certificate, CertProject, CertStatus, LetterMode, LookupMode, Participant, ProjectStatus, SerialCounter,
                     Signer, Stamp)
from .pdfwriter import PdfBuilder

logger = logging.getLogger(__name__)

PREVIEW_WIDTH = 1400
B_SERIAL, B_DATE, B_TITLE, B_LETTER = "شماره گواهی", "تاریخ صدور", "عنوان گواهی", "شماره نامه"
B_INSTRUCTOR, B_EXEC, B_LEVEL, B_SCOPE = "آموزش‌دهنده", "تاریخ اجرا", "مقطع آموزشی", "نوع دوره"
TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{20,40}$")
SAMPLE_NAME = "نام نمونه"


# ───────────────────────── تاریخ و شماره ─────────────────────────
def jalali_str(d) -> str:
    if not d:
        return ""
    jy, jm, jd = gregorian_to_jalali(d.year, d.month, d.day)
    return f"{jy:04d}/{jm:02d}/{jd:02d}"


def format_serial(prefix: str, n: int) -> str:
    return f"{prefix}{n:04d}"


# ───────────────────────── شمارهٔ گواهی (کاملاً خودکار) ─────────────────────────
def serial_prefix_for(issue_date=None) -> str:
    """پیشوند خودکار: «CERT-<سال شمسی تاریخ صدور>-». نام پایه با تنظیم CERT_SERIAL_PREFIX قابل‌تغییر است."""
    base = "".join(ch for ch in str(getattr(settings, "CERT_SERIAL_PREFIX", "") or "CERT") if ch.isascii() and (ch.isalnum() or ch in "_")) or "CERT"
    d = issue_date or timezone.localdate()
    return f"{base}-{gregorian_to_jalali(d.year, d.month, d.day)[0]:04d}-"


def sample_serial(issue_date=None) -> str:
    return format_serial(serial_prefix_for(issue_date), 1)


def _max_existing_serial(prefix: str) -> int:
    top = 0
    for sv in Certificate.objects.filter(serial__startswith=prefix).values_list("serial", flat=True):
        tail = sv[len(prefix):]
        if tail.isdigit():
            top = max(top, int(tail))
    return top


def peek_last_serial(prefix: str) -> int:
    """آخرین عدد مصرف‌شدهٔ این پیشوند (بدون تغییر چیزی؛ برای پیش‌نمایش)."""
    c = SerialCounter.objects.filter(prefix=prefix).first()
    return c.last if c else _max_existing_serial(prefix)


def preview_serials(project, count: int) -> list:
    """شماره‌هایی که اگر همین حالا فعال شود به افراد بدون گواهی می‌رسد (نهایی‌شان هنگام فعال‌سازی ثبت می‌شود)."""
    if count <= 0:
        return []
    prefix = serial_prefix_for(project.issue_date)
    last = peek_last_serial(prefix)
    return [format_serial(prefix, last + 1 + i) for i in range(count)]


def allocate_serials(prefix: str, count: int) -> list:
    """
    `count` شمارهٔ پشت‌سرهم و یکتا می‌گیرد و در شمارنده ثبت می‌کند. باید داخل transaction.atomic صدا زده شود
    (قفل ردیف شمارنده تا پایان تراکنش می‌ماند و دو فعال‌سازی هم‌زمان شمارهٔ یکسان نمی‌گیرند).
    """
    if count <= 0:
        return []
    counter, _ = SerialCounter.objects.select_for_update().get_or_create(
        prefix=prefix, defaults={"last": _max_existing_serial(prefix)})
    first = counter.last + 1
    counter.last += count
    counter.save(update_fields=["last"])
    return [format_serial(prefix, first + i) for i in range(count)]


# ───────────────────────── شمارهٔ نامه: «شماره» یا «شماره/سریال» ─────────────────────────
LETTER_SERIAL_MAX_DIGITS = 9


def clean_letter_serial(raw) -> str:
    """سریال نامه: فقط رقم (فارسی/عربی هم پذیرفته و انگلیسی می‌شود). نامعتبر → ''."""
    v = to_ascii_digits(str(raw or "")).strip()
    return v if v.isdigit() and len(v) <= LETTER_SERIAL_MAX_DIGITS else ""


def letter_text(number, serial="") -> str:
    """«شماره» تنها، یا «شماره/سریال» اگر سریال هم داده شده باشد؛ اگر فقط سریال باشد همان."""
    parts = [p for p in (" ".join(str(number or "").split()), str(serial or "").strip()) if p]
    return "/".join(parts)


def fixed_letters(project, count: int) -> list:
    """
    شمارهٔ نامهٔ `count` گواهی بعدیِ حالت «شماره و سریال»: [(متن, سریال‌عددی|None)].
    * فقط شماره: همه همان شماره.      * شماره + سریال: همه «شماره/سریال».
    * با تیک افزایش: ۲۱، ۲۲، … و پس از فعال‌سازی دوباره، ادامه از بزرگ‌ترین سریال ثبت‌شده (هرگز تکرار/عقب‌گرد).
    """
    number, serial = project.letter_number, project.letter_serial or ""
    if not serial:
        return [(letter_text(number), None)] * count
    if not project.letter_serial_increment:
        return [(letter_text(number, serial), None)] * count
    first = int(serial)
    if project.pk:
        last = project.certificates.exclude(letter_seq=None).aggregate(m=Max("letter_seq"))["m"]
        if last is not None:
            first = max(first, last + 1)
    return [(letter_text(number, str(first + i).zfill(len(serial))), first + i) for i in range(count)]


# ───────────────────────── لینک استعلامِ امضاشده (بدون دیتابیس) ─────────────────────────
_SIG_BYTES = 12
_MAX_NAME, _MAX_TITLE = 60, 70


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _signing_key() -> bytes:
    return (getattr(settings, "CERT_SIGNING_KEY", "") or settings.SECRET_KEY).encode()


def _sign(payload_b64: str) -> str:
    return _b64(hmac.new(_signing_key(), b"cert1." + payload_b64.encode("ascii"), hashlib.sha256).digest()[:_SIG_BYTES])


def make_token(name: str, title: str, date: str, serial: str) -> str:
    data = [str(name)[:_MAX_NAME], str(title)[:_MAX_TITLE], str(date)[:12], str(serial)[:24]]
    payload = _b64(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    return f"{payload}.{_sign(payload)}"


def parse_token(token: str):
    """→ {'name','title','date','serial'} اگر امضا درست باشد، وگرنه None."""
    try:
        payload, sig = str(token).split(".", 1)
        if not hmac.compare_digest(sig, _sign(payload)):
            return None
        name, title, date, serial = json.loads(_unb64(payload).decode("utf-8"))
        return {"name": str(name), "title": str(title), "date": str(date), "serial": str(serial)}
    except (ValueError, TypeError, UnicodeError):
        return None


def verify_url(token: str, request=None) -> str:
    path = reverse("certificates:verify", args=[token])
    base = (getattr(settings, "CERT_VERIFY_BASE_URL", "") or "").rstrip("/")
    if base:
        return base + path
    return request.build_absolute_uri(path) if request is not None else path


def receipt_url(slug: str, request=None) -> str:
    """نشانی صفحهٔ عمومی «دریافت گواهی من» برای یک پروژه."""
    path = reverse("certificates:receipt", args=[slug])
    base = (getattr(settings, "CERT_VERIFY_BASE_URL", "") or "").rstrip("/")
    if base:
        return base + path
    return request.build_absolute_uri(path) if request is not None else path


# ───────────────────────── کش تصویرها (حافظه) ─────────────────────────
_BG_CACHE: "OrderedDict[tuple, Image.Image]" = OrderedDict()
_SIG_CACHE: "OrderedDict[tuple, Image.Image]" = OrderedDict()
_LOCK = threading.Lock()
_BG_MAX_BYTES = 64 * 1024 * 1024


class TemplateFileError(OSError):
    """فایل تصویر قالب یا امضا از روی دیسک پاک شده یا خراب است."""


def _file_key(field_file):
    try:
        st = os.stat(field_file.path)
        return (field_file.path, st.st_mtime_ns, st.st_size)
    except (NotImplementedError, OSError, ValueError):
        return None


def _load_image(field_file, cache, limit, max_bytes=None):
    key = _file_key(field_file)
    if key is not None:
        with _LOCK:
            hit = cache.get(key)
            if hit is not None:
                cache.move_to_end(key)
                return hit
    try:
        with field_file.open("rb") as fh:
            im = Image.open(fh)
            im.load()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
        raise TemplateFileError(f"image unreadable: {type(exc).__name__}") from exc
    if key is not None and (max_bytes is None or im.width * im.height * 4 <= max_bytes):
        with _LOCK:
            cache[key] = im
            cache.move_to_end(key)
            while len(cache) > limit:
                cache.popitem(last=False)
    return im


def load_background(template) -> Image.Image:
    return _load_image(template.background, _BG_CACHE, 2, _BG_MAX_BYTES)


def clear_memory_caches():
    with _LOCK:
        _BG_CACHE.clear()
        _SIG_CACHE.clear()


def signer_assets(ids) -> dict:
    assets = {}
    for s in Signer.objects.filter(pk__in=[i for i in ids if i]):
        assets[s.pk] = {
            "signature": _load_image(s.signature, _SIG_CACHE, 16) if s.signature else None,
            "name": s.name, "title": s.title,
        }
    return assets


def stamp_assets(ids) -> dict:
    """{شناسهٔ مهر: تصویر PIL} برای رندر (مهر و نشان‌ها از امضاکننده‌ها جدا هستند)."""
    return {st.pk: _load_image(st.image, _SIG_CACHE, 16) for st in Stamp.objects.filter(pk__in=[i for i in ids if i]) if st.image}


# ───────────────────────── ردیف‌ها و «کار» (نمای محاسباتی روی پروژه) ─────────────────────────
PREVIEW_TOKEN = "preview"


@dataclass
class Row:
    n: int                                   # شمارهٔ ردیف (از ۱)
    data: dict
    name: str = ""
    problems: list = field(default_factory=list)   # [{"l": "error"|"warn", "m": ...}]
    has_error: bool = False
    skipped: bool = False
    serial: str = ""
    letter: str = ""                         # شمارهٔ نامهٔ ثبت‌شده (گواهی صادرشده) یا نمونهٔ حالت «شماره و سریال»
    letter_seq: int | None = None
    verify_id: str = ""                      # شناسهٔ استعلام (فقط پس از صدور)
    cert_status: str = ""                    # "" | valid | revoked
    national: str = ""
    personnel: str = ""

    @property
    def included(self) -> bool:
        return not self.skipped and not self.has_error

    @property
    def issued(self) -> bool:
        return bool(self.verify_id)


def _all_cols(columns, col):
    return col if col in columns else ""


class Job:
    """نمای محاسباتی روی یک CertProject؛ افراد (Participant) تنبل خوانده می‌شوند."""

    def __init__(self, project: CertProject):
        self.project = project
        self._parts = None
        self._rows = None
        self._map = None

    # ── ساخت/بارگذاری ──
    @classmethod
    def create(cls, user, template, title, columns, rows, sheet="", description=""):  # template اختیاری است (قالب در مرحلهٔ ۳ انتخاب می‌شود)
        nat_col, per_col = excel.detect_identifier_columns(columns)
        project = CertProject.objects.create(
            owner=user, title=(title or (template.title if template else "پروژهٔ جدید"))[:200], description=description, template=template,
            sheet=sheet, columns=list(columns), name_pattern=excel.guess_name_pattern(columns),
            national_col=nat_col, personnel_col=per_col,
            status=ProjectStatus.CONFIGURING,
        )
        job = cls(project)
        job._store_rows(columns, rows)
        job.resync()
        job.refresh_status()
        return job

    @classmethod
    def load(cls, pk, user):
        from .permissions import projects_for

        try:
            pk = int(pk)
        except (TypeError, ValueError):
            return None
        project = projects_for(user).select_related("template", "owner").filter(pk=pk).first()
        return cls(project) if project else None

    def _store_rows(self, columns, rows):
        nat_i = [i for i, c in enumerate(columns) if excel.is_national_code_header(c)]
        parts = []
        for n, r in enumerate(rows, start=1):
            r = list(r)
            for i in nat_i:
                r[i] = excel.fix_national_code(r[i])
            parts.append(Participant(project=self.project, row_no=n, data=dict(zip(columns, r))))
        Participant.objects.bulk_create(parts, batch_size=500)

    def replace_rows(self, columns, rows, sheet=""):
        """فهرست افراد را عوض می‌کند (فقط پیش از فعال‌سازی/صدور)."""
        with transaction.atomic():
            self.project.participants.all().delete()
            nat_col, per_col = excel.detect_identifier_columns(columns)
            p = self.project
            p.columns, p.sheet, p.column_map = list(columns), sheet, {}
            p.name_pattern = excel.guess_name_pattern(columns)
            p.national_col, p.personnel_col = nat_col, per_col
            p.save()
            self._store_rows(columns, rows)
        self._reset()
        self.resync()
        self.refresh_status()

    def _reset(self):
        self._parts = self._rows = self._map = None

    # ── ویژگی‌ها ──
    pk = property(lambda self: self.project.pk)
    title = property(lambda self: self.project.title)
    columns = property(lambda self: self.project.columns or [])
    sheet = property(lambda self: self.project.sheet)
    name_pattern = property(lambda self: self.project.name_pattern)
    issue_date = property(lambda self: self.project.issue_date or timezone.localdate())   # خالی = تاریخ روز (هنگام فعال‌سازی ثبت می‌شود)
    letter_mode = property(lambda self: self.project.letter_mode)
    letter_number = property(lambda self: self.project.letter_number)
    letter_serial = property(lambda self: self.project.letter_serial)
    letter_serial_increment = property(lambda self: self.project.letter_serial_increment)
    status = property(lambda self: self.project.status)

    @property
    def template(self):
        return self.project.template

    @property
    def row_count(self):
        return len(self.participants())

    def participants(self):
        if self._parts is None:
            self._parts = list(self.project.participants.select_related("certificate"))
        return self._parts

    def update(self, **kw):
        p = self.project
        for k, v in kw.items():
            setattr(p, k, v)
        p.save()
        self._reset()
        self.resync()
        self.refresh_status()

    def resync(self):
        """نام و کلیدهای جست‌وجو را از روی داده‌ها و تنظیمات دوباره حساب و ذخیره می‌کند."""
        cols = self.columns
        nat, per = _all_cols(cols, self.project.national_col), _all_cols(cols, self.project.personnel_col)
        changed = []
        for part in self.project.participants.all():
            name = self.holder_name(part.data)
            nk = excel.lookup_key(part.data.get(nat, "")) if nat else ""
            pk_ = excel.lookup_key(part.data.get(per, "")) if per else ""
            if (part.name, part.national_key, part.personnel_key) != (name, nk, pk_):
                part.name, part.national_key, part.personnel_key = name, nk, pk_
                changed.append(part)
        if changed:
            Participant.objects.bulk_update(changed, ["name", "national_key", "personnel_key"], batch_size=500)
        self._reset()

    def refresh_status(self):
        """پیش‌نویس/تنظیم/آماده را خودکار از روی موانع صدور تعیین می‌کند (فعال/غیرفعال/بایگانی دست‌نخورده)."""
        p = self.project
        if p.status in (ProjectStatus.DRAFT, ProjectStatus.CONFIGURING, ProjectStatus.READY):
            new = ProjectStatus.READY if not self.blockers() else ProjectStatus.CONFIGURING
            if new != p.status:
                p.status = new
                p.save(update_fields=["status", "updated_at"])

    # ── تطبیق متغیر ← ستون ──
    def mapping_state(self):
        """[{'var','column','kind'}] ؛ kind: manual | exact | guess | missing."""
        variables = external_variables(self.template.design) if self.template else []
        cols = set(self.columns)
        saved = self.project.column_map or {}
        sug = excel.suggest_mapping(variables, self.columns)
        out = []
        for v in variables:
            col = saved.get(v)
            if col and col in cols:
                out.append({"var": v, "column": col, "kind": "manual"})
            else:
                c, kind = sug.get(v, (None, ""))
                out.append({"var": v, "column": c or "", "kind": kind or "missing"})
        return out

    def effective_map(self) -> dict:
        if self._map is None:
            self._map = {m["var"]: m["column"] for m in self.mapping_state() if m["column"]}
        return self._map

    def values_for(self, data: dict) -> dict:
        values = {c: data.get(c, "") for c in self.columns}
        for var, col in self.effective_map().items():
            values[var] = data.get(col, "")
        for name in BUILTIN_VARIABLES:      # آماده‌ها همیشه از سیستم می‌آیند
            values.pop(name, None)
        return values

    def holder_name(self, data: dict) -> str:
        pattern = self.name_pattern or excel.guess_name_pattern(self.columns)
        return rendering.compose_text(pattern, self.values_for(data), digits=False)[:200]

    # ── ردیف‌ها و بررسی ──
    def rows(self) -> list:
        if self._rows is not None:
            return self._rows
        project = self.project
        mapped = self.effective_map()
        variables = [m["var"] for m in self.mapping_state()]
        nat_cols = [c for c in self.columns if excel.is_national_code_header(c)]
        parts = self.participants()

        # شمارش یکتایی (فقط ردیف‌های کنار نگذاشته‌شده)
        nat_count = Counter(p.national_key for p in parts if p.national_key and not p.skipped)
        per_count = Counter(p.personnel_key for p in parts if p.personnel_key and not p.skipped)
        nat_rows, per_rows = {}, {}
        for p in parts:
            if p.skipped:
                continue
            if nat_count.get(p.national_key, 0) > 1:
                nat_rows.setdefault(p.national_key, []).append(p.row_no)
            if per_count.get(p.personnel_key, 0) > 1:
                per_rows.setdefault(p.personnel_key, []).append(p.row_no)

        has_nat_col = bool(_all_cols(self.columns, project.national_col))
        has_per_col = bool(_all_cols(self.columns, project.personnel_col))
        mode = project.lookup_mode
        out = []
        for part in parts:
            cert = getattr(part, "certificate", None) if hasattr(part, "certificate") else None
            row = Row(n=part.row_no, data=part.data, name=part.name, skipped=part.skipped,
                      national=part.national_key, personnel=part.personnel_key)
            if cert is not None:
                row.verify_id, row.cert_status, row.serial = cert.verify_id, cert.status, cert.serial
                row.letter, row.letter_seq = cert.letter, cert.letter_seq
            probs = row.problems
            if not part.skipped:
                if (has_nat_col or has_per_col) and not part.national_key and not part.personnel_key:
                    probs.append({"l": "error", "k": "no_id", "m": "هیچ‌کدام از «کد ملی» و «شمارهٔ پرسنلی» وارد نشده است (حداقل یکی لازم است)."})
                if part.national_key and nat_count[part.national_key] > 1:
                    others = [str(r) for r in nat_rows[part.national_key] if r != part.row_no]
                    probs.append({"l": "error", "k": "dup_nat", "m": f"کد ملی تکراری (ردیف‌های {'، '.join(others)})."})
                if part.personnel_key and per_count[part.personnel_key] > 1:
                    others = [str(r) for r in per_rows[part.personnel_key] if r != part.row_no]
                    probs.append({"l": "error", "k": "dup_per", "m": f"شمارهٔ پرسنلی تکراری (ردیف‌های {'، '.join(others)})."})
                if not row.name:
                    probs.append({"l": "error", "k": "no_name", "m": "نام صاحب گواهی خالی است."})
                if not project.ignore_warnings:
                    for v in variables:
                        col = mapped.get(v)
                        if col and not str(part.data.get(col, "")).strip():
                            probs.append({"l": "warn", "k": "empty_var", "m": f"مقدار «{v}» خالی است."})
                    for c in nat_cols:
                        val = str(part.data.get(c, "")).strip()
                        if val and not excel.valid_national_code(val):
                            probs.append({"l": "warn", "k": "bad_nat", "m": f"«{c}» معتبر به نظر نمی‌رسد."})
                    if mode == "national" and not part.national_key:
                        probs.append({"l": "warn", "m": "کد ملی ندارد؛ با روش دریافتِ «فقط کد ملی» نمی‌تواند گواهی بگیرد."})
                    if mode == "personnel" and not part.personnel_key:
                        probs.append({"l": "warn", "m": "شمارهٔ پرسنلی ندارد؛ با روش دریافتِ «فقط پرسنلی» نمی‌تواند گواهی بگیرد."})
            row.has_error = any(p["l"] == "error" for p in probs)
            out.append(row)
        # شمارهٔ گواهی و شمارهٔ نامهٔ افرادِ هنوز بدون گواهی: نمونهٔ همان چیزی که هنگام فعال‌سازی ثبت می‌شود
        todo = [r for r in out if r.included and not r.serial]
        for r, sv in zip(todo, preview_serials(project, len(todo))):
            r.serial = sv
        if project.letter_mode == LetterMode.FIXED:
            for r, (text, seq) in zip([r for r in out if r.included and not r.issued], fixed_letters(project, len(todo))):
                r.letter, r.letter_seq = text, seq
        self._rows = out
        return out

    def row(self, n: int):
        for r in self.rows():
            if r.n == n:
                return r
        return None

    def participant(self, n: int):
        return next((p for p in self.participants() if p.row_no == n), None)

    # ── شمارهٔ نامه (در طراح قالب تنظیم می‌شود) ──
    @property
    def uses_letter(self) -> bool:
        """قالب انتخاب‌شده متغیر {شماره نامه} را چاپ می‌کند؟"""
        tpl = self.template
        if tpl is None:
            return False
        key = norm_name(B_LETTER)
        return any(norm_name(v) == key for v in design_variables(tpl.design))

    @property
    def letter_configured(self) -> bool:
        """شمارهٔ نامه در طراح مشخص شده است؟ (حالت «همان شمارهٔ گواهی» همیشه آماده است)"""
        p = self.project
        if p.letter_mode == LetterMode.SERIAL:
            return True
        if p.letter_mode == LetterMode.COLUMN:
            return bool(p.letter_number and p.letter_number in self.columns)
        return bool((p.letter_number or "").strip() or (p.letter_serial or "").strip())

    def letter_summary(self) -> str:
        """توضیح کوتاه تنظیم فعلی شمارهٔ نامه برای نمایش در مرحلهٔ انتشار (فقط خواندنی)."""
        p = self.project
        if p.letter_mode == LetterMode.SERIAL:
            return "همان شمارهٔ خودکار گواهی"
        if p.letter_mode == LetterMode.COLUMN:
            return f"از ستون «{p.letter_number}» فایل اکسل" if p.letter_number else ""
        first = letter_text(p.letter_number, p.letter_serial)
        if first and p.letter_serial and p.letter_serial_increment:
            return f"{first} (سریال برای هر گواهی یکی زیاد می‌شود)"
        return first

    def blocker_groups(self) -> dict:
        """موانع صدور به‌تفکیک مرحله: data (مرحلهٔ ۲)، template (مرحلهٔ ۳)، issue (مرحلهٔ ۴)."""
        tpl = self.template
        data, tp, issue = [], [], []
        if not (_all_cols(self.columns, self.project.national_col) or _all_cols(self.columns, self.project.personnel_col)):
            data.append("ستون «کد ملی» یا «شمارهٔ پرسنلی» مشخص نشده است (حداقل یکی لازم است).")
        rows = self.rows()
        n_err = sum(1 for r in rows if r.has_error and not r.skipped)
        if n_err:
            data.append(f"{n_err} ردیف خطا دارد؛ اصلاح یا کنار بگذارید.")
        if not any(r.included for r in rows):
            data.append("هیچ ردیف سالمی برای ساخت نمانده است.")
        if tpl is None:
            tp.append("قالبی برای این پروژه انتخاب نشده است.")
        else:
            if not tpl.design:
                tp.append("قالب هنوز طراحی نشده است.")
            state = self.mapping_state()
            miss = [m["var"] for m in state if not m["column"]]
            if miss:
                tp.append("این متغیرها به ستونی وصل نشده‌اند: " + "، ".join(miss))
            guess = [m for m in state if m["kind"] == "guess"]
            if guess:
                tp.append("تطبیق حدسی را تأیید کنید (دکمهٔ «تأیید تطبیق ستون‌ها»): "
                          + "، ".join(f"{m['var']} ← {m['column']}" for m in guess))
            ids = tpl.signer_ids
            if ids and Signer.objects.filter(pk__in=ids, is_active=True).count() != len(ids):
                tp.append("یکی از امضاکننده‌های قالب غیرفعال یا حذف شده است.")
            mids = tpl.stamp_ids
            if mids and Stamp.objects.filter(pk__in=mids, is_active=True).count() != len(mids):
                tp.append("یکی از مهر و نشان‌های قالب غیرفعال یا حذف شده است.")
            if self.uses_letter and not self.letter_configured:
                tp.append("شمارهٔ نامه مشخص نشده است؛ در طراح قالب، کشوی «شماره» را پر کنید.")
        if not self.issue_date:
            issue.append("تاریخ صدور را مشخص کنید.")
        return {"data": data, "template": tp, "issue": issue}

    def blockers(self) -> list:
        """دلایلی که هنوز نمی‌شود پروژه را فعال کرد/گواهی ساخت (به ترتیب مراحل)."""
        g = self.blocker_groups()
        return g["data"] + g["template"] + g["issue"]

    def uniqueness_summary(self) -> dict:
        """شمارش مشکلات داده برای مرحلهٔ «بررسی و یکتایی» (فقط ردیف‌های کنار نگذاشته‌شده)."""
        c = Counter()
        for r in self.rows():
            if r.skipped:
                continue
            for k in {p.get("k") for p in r.problems if p.get("k")}:
                c[k] += 1
        return dict(c)

    def included_rows(self) -> list:
        return [r for r in self.rows() if r.included]

    def confirm_mapping(self):
        """تطبیق فعلی (شامل حدس‌های تأییدشده توسط کاربر) را قطعی ذخیره می‌کند."""
        self.update(column_map={m["var"]: m["column"] for m in self.mapping_state() if m["column"]})

    # ── ویرایش ردیف ──
    def update_row(self, n: int, values: dict):
        part = self.participant(n)
        if part is None:
            return False
        data = dict(part.data)
        for c in self.columns:
            if c in values:
                data[c] = str(values[c]).strip()[:500]
        nat_i = [c for c in self.columns if excel.is_national_code_header(c)]
        for c in nat_i:
            data[c] = excel.fix_national_code(data.get(c, ""))
        part.data = data
        part.save(update_fields=["data"])
        self.resync()
        return True

    def set_skipped(self, ns, skipped: bool):
        ns = set(ns)
        issued = {p.row_no for p in self.participants() if getattr(p, "certificate", None) is not None}
        ns -= issued                       # گواهی صادرشده را کنار نمی‌گذاریم؛ باید ابطال شود
        self.project.participants.filter(row_no__in=ns).update(skipped=skipped)
        self._reset()
        self.refresh_status()


# ───────────────────────── فعال‌سازی و صدور شناسنامهٔ گواهی ─────────────────────────
class ActivationError(Exception):
    pass


def activate(job: Job):
    """
    برای هر فردِ سالمِ بدون گواهی یک Certificate می‌سازد و پروژه را فعال می‌کند:
      * شمارهٔ گواهی: خودکار از شمارندهٔ یکتا (CERT-<سال شمسی>-0001، …)
      * شمارهٔ نامه: طبق تنظیم پروژه (شماره/سریال، ستون اکسل یا همان شمارهٔ گواهی) و ثبت‌شده؛ بعداً عوض نمی‌شود
      * شناسهٔ تصادفی استعلام (QR)
    خطا: ActivationError با پیام فارسی.
    """
    project = job.project
    problems = job.blockers()
    if problems:
        raise ActivationError(" ".join(problems))
    todo = [r for r in job.included_rows() if not r.issued]
    parts = {p.row_no: p for p in job.participants()}
    if not project.issue_date:                  # تاریخ صدور خودکار: روز فعال‌سازی (مدیر هم می‌تواند دستی بگذارد)
        project.issue_date = timezone.localdate()
        project.save(update_fields=["issue_date", "updated_at"])
    prefix = serial_prefix_for(project.issue_date)
    try:
        with transaction.atomic():
            serials = allocate_serials(prefix, len(todo))
            if project.letter_mode == LetterMode.FIXED:
                letters = fixed_letters(project, len(todo))
            elif project.letter_mode == LetterMode.COLUMN:
                col = project.letter_number
                letters = [(str(r.data.get(col, "")).strip()[:80], None) for r in todo]
            else:
                letters = [(sv, None) for sv in serials]
            Certificate.objects.bulk_create([
                Certificate(project=project, participant=parts[r.n], serial=sv, letter=lt[:80], letter_seq=seq)
                for r, sv, (lt, seq) in zip(todo, serials, letters)
            ])
            project.status = ProjectStatus.ACTIVE
            project.activated_at = project.activated_at or timezone.now()
            project.save(update_fields=["status", "activated_at", "updated_at"])
    except IntegrityError:
        raise ActivationError("ثبت شمارهٔ گواهی با تداخل روبه‌رو شد؛ لطفاً یک‌بار دیگر فعال‌سازی را بزنید.") from None
    job._reset()
    return len(todo)


def set_certificate_status(cert: Certificate, user, revoke: bool, reason: str = ""):
    cert.status = CertStatus.REVOKED if revoke else CertStatus.VALID
    cert.revoked_at = timezone.now() if revoke else None
    cert.revoked_by = user if revoke else None
    cert.revoke_reason = reason[:200] if revoke else ""
    cert.save(update_fields=["status", "revoked_at", "revoked_by", "revoke_reason"])


# ───────────────────────── رندر ─────────────────────────
def letter_value(job: Job, row: Row | None) -> str:
    """
    شمارهٔ نامهٔ یک ردیف. گواهی صادرشده: مقدار ثبت‌شده در همان لحظهٔ صدور. وگرنه بر اساس روش پروژه:
    «شماره/سریال» (حالت دستی)، از ستون اکسل، یا همان شمارهٔ گواهی.
    """
    if row is not None and row.letter:
        return row.letter
    mode = job.letter_mode
    if mode == "column":
        col = job.letter_number
        return str(row.data.get(col, "")).strip() if row is not None and col else ""
    if mode == "serial":
        return row.serial if row and row.serial else sample_serial(getattr(job, "issue_date", None))
    return letter_text(job.letter_number, getattr(job, "letter_serial", ""))


def exec_range_str(project) -> str:
    """زمان اجرای دوره: «۱۴۰۵/۰۸/۰۱ تا ۱۴۰۵/۰۸/۰۵»، یا فقط یک تاریخ؛ خالی اگر ثبت نشده."""
    a, b = jalali_str(project.executed_from), jalali_str(project.executed_to)
    if a and b and a != b:
        return f"{a} تا {b}"
    return a or b


def row_builtin_values(job: Job, row: Row | None) -> dict:
    p = job.project
    return {B_SERIAL: (row.serial if row and row.serial else sample_serial(job.issue_date)), B_DATE: jalali_str(job.issue_date),
            B_TITLE: job.title, B_LETTER: letter_value(job, row),
            B_INSTRUCTOR: p.instructor_name, B_EXEC: exec_range_str(p),
            B_LEVEL: p.get_edu_level_display() if p.edu_level else "",
            B_SCOPE: p.get_course_scope_display() if p.course_scope else ""}


def token_for(job: Job, row: Row | None) -> str:
    """شناسهٔ داخل QR: برای گواهی صادرشده شناسهٔ تصادفی دیتابیس؛ برای پیش‌نمایش مقدار ثابت «preview»."""
    return row.verify_id if row is not None and row.verify_id else PREVIEW_TOKEN


# ساخت تصویر گواهی CPU و RAM سنگینی دارد (۶۰ تا ۱۲۰ms و حدود ۷۰ مگابایت برای هر رندر هم‌زمان). نخ‌های بیشتر سرعت را بالا
# نمی‌برند ولی حافظه را چند برابر می‌کنند؛ پس تعداد رندرِ هم‌زمان در هر پروسس محدود است و بقیه چند لحظه صف می‌کشند.
_RENDER_SLOTS = threading.BoundedSemaphore(max(1, int(getattr(settings, "CERT_MAX_CONCURRENT_RENDERS", 2))))
_RENDER_WAIT = float(getattr(settings, "CERT_RENDER_WAIT_SECONDS", 60))


def render_row(job: Job, row: Row, request=None, max_width=None) -> Image.Image:
    acquired = _RENDER_SLOTS.acquire(timeout=_RENDER_WAIT)
    if not acquired:      # نباید پیش بیاید؛ اگر آمد، به‌جای خطا بدون سقف ادامه می‌دهیم (دسترس‌پذیری مهم‌تر از حافظه است)
        logger.warning("certificate render slot wait timed out; rendering without a slot")
    try:
        tpl = job.template
        bg = load_background(tpl)
        values = job.values_for(row.data)
        values.update(row_builtin_values(job, row))
        return rendering.render_certificate(
            bg, tpl.design or [], values, make_resolver(), signer_assets(tpl.signer_ids),
            verify_url(token_for(job, row), request), max_width=max_width, stamps=stamp_assets(tpl.stamp_ids),
        )
    finally:
        if acquired:
            _RENDER_SLOTS.release()


# ───────────────────────── کش پیش‌نمایش گواهی‌های صادرشده ─────────────────────────
# فقط تصویر کوچک/پیش‌نمایش (نه دانلود PNG/PDF) و فقط برای گواهی صادرشده. کلید، اثر انگشتِ همهٔ ورودی‌های رندر است
# (متن‌ها، طرح و پس‌زمینهٔ قالب، امضا و مهر، نشانی QR و عرض)؛ پس با هر تغییری خودبه‌خود کلید تازه می‌سازد.
PREVIEW_CACHE_VERSION = 1


def _preview_cache_key(job: Job, row: Row, request, max_width):
    ttl = int(getattr(settings, "CERT_PREVIEW_CACHE_SECONDS", 600))
    if ttl <= 0 or not max_width or not row.verify_id:
        return None, 0
    try:
        tpl = job.template
        values = job.values_for(row.data)
        values.update(row_builtin_values(job, row))
        signer_ids = [i for i in tpl.signer_ids if i]
        stamp_ids = [i for i in tpl.stamp_ids if i]
        signers = list(Signer.objects.filter(pk__in=signer_ids).order_by("pk")
                       .values_list("pk", "name", "title", "signature", "updated_at"))
        stamps = list(Stamp.objects.filter(pk__in=stamp_ids).order_by("pk").values_list("pk", "image", "updated_at"))
        payload = json.dumps(
            [PREVIEW_CACHE_VERSION, tpl.pk, tpl.updated_at, tpl.background.name, tpl.design, values, signers, stamps,
             verify_url(token_for(job, row), request), max_width],
            default=str, sort_keys=True, ensure_ascii=False,
        )
        return "certprev:" + hashlib.sha256(payload.encode()).hexdigest(), ttl
    except Exception:  # noqa: BLE001 — کش اختیاری است؛ هر مشکلی یعنی بدون کش رندر کن
        logger.warning("certificate preview cache key failed", exc_info=True)
        return None, 0


def row_for_participant(part: Participant, cert: Certificate | None) -> Row:
    return Row(n=part.row_no, data=part.data, name=part.name, serial=cert.serial if cert else "",
               letter=cert.letter if cert else "", letter_seq=cert.letter_seq if cert else None,
               verify_id=cert.verify_id if cert else "", cert_status=cert.status if cert else "")


def jpeg_bytes(job: Job, row: Row, request=None, max_width=None) -> bytes:
    key, ttl = _preview_cache_key(job, row, request, max_width)
    if key:
        hit = cache.get(key)
        if hit is not None:
            return hit
    img = render_row(job, row, request, max_width)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=92 if not max_width else 85, subsampling=0)
    data = buf.getvalue()
    if key:
        cache.set(key, data, ttl)
    return data


def png_bytes(job: Job, row: Row, request=None, max_width=None) -> bytes:
    img = render_row(job, row, request, max_width)
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=False, compress_level=3)
    return buf.getvalue()


def _jpeg_size(data: bytes):
    with Image.open(io.BytesIO(data)) as im:
        return im.size


def pdf_bytes(job: Job, row: Row, request=None) -> bytes:
    jpg = jpeg_bytes(job, row, request)
    buf = io.BytesIO()
    pdf = PdfBuilder(buf)
    w, h = _jpeg_size(jpg)
    pdf.add_jpeg_page(jpg, w, h)
    pdf.finish()
    return buf.getvalue()


# ───────────────────────── دانلود گروهی (ZIP از PDFهای جدا؛ ذخیره نمی‌شود) ─────────────────────────
def safe_filename(s: str, limit=60) -> str:
    s = re.sub(r"[\\/:*?\"<>|\x00-\x1f]", " ", str(s or ""))
    return re.sub(r"\s+", " ", s).strip(" .")[:limit] or "certificate"


def chunk_ranges(total: int, size: int):
    size = max(1, size)
    return [(i, min(i + size, total)) for i in range(0, total, size)]


def build_zip(job: Job, rows, request=None):
    tmp = tempfile.SpooledTemporaryFile(max_size=32 * 1024 * 1024)
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED) as zf:   # PDF خودش فشرده است
        for r in rows:
            zf.writestr(f"{r.n:04d}-{safe_filename(r.name)}.pdf", pdf_bytes(job, r, request))
    tmp.seek(0)
    return tmp


# ───────────────────────── «گواهی‌های من»: جست‌وجوی سراسری در همهٔ پروژه‌های فعال ─────────────────────────
PORTAL_MAX_CERTS = 40          # سقف تعداد گواهی در یک نتیجه (جلوگیری از ZIP بسیار سنگین)
PORTAL_THUMB_WIDTH = 560


def portal_allow_personnel() -> bool:
    return bool(getattr(settings, "CERT_PORTAL_ALLOW_PERSONNEL", True))


def find_portal_certificates(raw) -> list:
    """
    همهٔ گواهی‌های صادرشدهٔ یک نفر در پروژه‌های «فعال» (جدیدترین اول).
    * کد ملی در همهٔ پروژه‌ها تطبیق می‌خورد؛ شمارهٔ پرسنلی فقط اگر CERT_PORTAL_ALLOW_PERSONNEL روشن باشد.
    * روش دریافتِ خودِ هر پروژه (lookup_mode) رعایت می‌شود.
    * اگر در یک پروژه بیش از یک نفر با این کد منطبق باشد (ابهام)، آن پروژه برای ایمنی نمایش داده نمی‌شود.
    """
    key = excel.lookup_key(raw)
    if len(key) < 4:
        return []
    q = Q(project__lookup_mode__in=[LookupMode.EITHER, LookupMode.NATIONAL], national_key=key)
    if portal_allow_personnel():
        q |= Q(project__lookup_mode__in=[LookupMode.EITHER, LookupMode.PERSONNEL], personnel_key=key)
    parts = list(
        Participant.objects.filter(q, project__status=ProjectStatus.ACTIVE, skipped=False, certificate__isnull=False)
        .select_related("certificate", "project", "project__template")
        .order_by("-certificate__issued_at", "-project_id")[:PORTAL_MAX_CERTS * 3]
    )
    per_project = Counter(p.project_id for p in parts)
    out = []
    for p in parts:
        if per_project[p.project_id] != 1:
            continue
        cert = p.certificate
        cert.participant, cert.project = p, p.project      # بدون کوئری اضافه
        out.append(cert)
    return out[:PORTAL_MAX_CERTS]


FILE_SEP = " ـ "      # کشیده (ـ) بین بخش‌های نام فایل: «عنوان دوره ـ نام فرد ـ سال»


def cert_year(cert) -> str:
    """سال شمسی صدور (با ارقام فارسی): از تاریخ صدور پروژه، وگرنه از زمان ثبت گواهی."""
    d = cert.project.issue_date
    if not d and cert.issued_at:
        d = timezone.localtime(cert.issued_at).date()
    return to_persian_digits(gregorian_to_jalali(d.year, d.month, d.day)[0]) if d else ""


def cert_file_base(cert) -> str:
    """نام فایل (بدون پسوند) و عنوان چاپ: «دورهٔ هوش مصنوعی ـ امین سلطانی ـ ۱۴۰۵»."""
    name = str(getattr(cert.participant, "name", "") or "").strip()
    parts = [safe_filename(cert.project.title, 70), safe_filename(name, 50) if name else "", cert_year(cert)]
    return FILE_SEP.join(p for p in parts if p)


def portal_filename(cert, fmt: str, used=None) -> str:
    """نام فایل دانلود: «عنوان دوره ـ نام فرد ـ سال». اگر در یک ZIP دو فایل هم‌نام شد، شمارهٔ ترتیبی اضافه می‌شود."""
    base = cert_file_base(cert)
    name = f"{base}.{fmt}"
    if used is not None:
        n = 2
        while name in used:
            name = f"{base} ({to_persian_digits(n)}).{fmt}"
            n += 1
        used.add(name)
    return name


def portal_bytes(cert: Certificate, fmt: str, request=None, max_width=None):
    """→ (bytes, content_type) برای یک گواهی؛ fmt: jpg | png | pdf. هرگز ذخیره نمی‌شود."""
    job = Job(cert.project)
    row = row_for_participant(cert.participant, cert)
    if fmt == "jpg":
        return jpeg_bytes(job, row, request, max_width=max_width or PREVIEW_WIDTH), "image/jpeg"
    if fmt == "png":
        return png_bytes(job, row, request), "image/png"
    return pdf_bytes(job, row, request), "application/pdf"


def build_portal_zip(certs, fmt: str, request=None):
    """ZIP همهٔ گواهی‌های معتبر یک نفر؛ هر فایل با نام عنوان دوره."""
    tmp = tempfile.SpooledTemporaryFile(max_size=32 * 1024 * 1024)
    used = set()
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED) as zf:        # PDF/PNG خودش فشرده است
        for cert in certs:
            data, _ = portal_bytes(cert, fmt, request)
            zf.writestr(portal_filename(cert, fmt, used), data)
    tmp.seek(0)
    return tmp
