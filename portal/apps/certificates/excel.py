"""
خواندن فایل اکسل/CSV افراد و بررسی ردیف‌ها (بدون وابستگی به مدل‌های Django).

* xlsx با openpyxl (فقط‌خواندنی، بدون اجرای فرمول/ماکرو) و csv با تشخیص کدگذاری و جداکننده.
* سطر اول (اولین سطر غیرخالی) = نام ستون‌ها. ردیف‌های کاملاً خالی نادیده گرفته می‌شود.
* سلول عددی به متن تبدیل می‌شود (۱۲۳.۰ ← ۱۲۳)؛ سلول تاریخ ← تاریخ شمسی.
* فایل xls قدیمی پشتیبانی نمی‌شود (در اکسل «Save As → xlsx» کنید).
"""
import csv
import datetime
import io
import re
import zipfile

from .design import norm_name, to_ascii_digits

MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_UNCOMPRESSED = 60 * 1024 * 1024      # ضد zip-bomb
MAX_COLUMNS = 60


class ExcelError(ValueError):
    """خطای قابل‌نمایش به کاربر (پیام فارسی)."""


def _cell_text(v) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "بله" if v else "خیر"
    if isinstance(v, datetime.datetime):
        v = v.date()
    if isinstance(v, datetime.date):
        from apps.core.jalali import gregorian_to_jalali

        jy, jm, jd = gregorian_to_jalali(v.year, v.month, v.day)
        return f"{jy:04d}/{jm:02d}/{jd:02d}"
    if isinstance(v, datetime.time):
        return v.strftime("%H:%M")
    if isinstance(v, float):
        if v != v or v in (float("inf"), float("-inf")):
            return ""
        if v == int(v):
            return str(int(v))
        return f"{v:.10g}"
    return re.sub(r"[ \t\r\n]+", " ", str(v)).strip()


def _dedupe_headers(raw):
    out, seen = [], {}
    for i, h in enumerate(raw):
        name = _cell_text(h)
        if not name:
            name = f"ستون {i + 1}"
        key = norm_name(name)
        if key in seen:
            seen[key] += 1
            name = f"{name} ({seen[key]})"
        else:
            seen[key] = 1
        out.append(name)
    return out


def _from_rows(rows_iter, max_rows):
    header, data = None, []
    for row in rows_iter:
        cells = list(row)
        if header is None:
            if not any(_cell_text(c) for c in cells):
                continue
            while cells and not _cell_text(cells[-1]):  # ستون‌های خالی انتها
                cells.pop()
            if len(cells) > MAX_COLUMNS:
                raise ExcelError(f"تعداد ستون‌ها بیش از {MAX_COLUMNS} است؛ فایل درست انتخاب شده؟")
            header = _dedupe_headers(cells)
            continue
        vals = [_cell_text(c) for c in cells[: len(header)]]
        vals += [""] * (len(header) - len(vals))
        if not any(vals):
            continue
        data.append(vals)
        if len(data) > max_rows:
            raise ExcelError(f"تعداد ردیف‌ها بیش از {max_rows} است. فایل را به چند بخش تقسیم کنید.")
    if header is None:
        raise ExcelError("فایل خالی است یا سطر عنوان ستون‌ها پیدا نشد.")
    return header, data


def _read_xlsx(raw: bytes, max_rows):
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw))
        if sum(i.file_size for i in zf.infolist()) > MAX_UNCOMPRESSED:
            raise ExcelError("فایل اکسل بیش از حد بزرگ (فشرده‌شده) است.")
        if "xl/workbook.xml" not in zf.namelist():
            raise ExcelError("فایل انتخاب‌شده اکسل (xlsx) معتبر نیست.")
    except zipfile.BadZipFile:
        raise ExcelError("فایل انتخاب‌شده اکسل (xlsx) معتبر نیست.") from None
    import openpyxl

    try:
        wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    except Exception:  # noqa: BLE001 — هر خطای تجزیه = فایل خراب
        raise ExcelError("خواندن فایل اکسل ممکن نشد؛ فایل خراب یا رمزدار است.") from None
    try:
        last = None
        for ws in wb.worksheets:
            try:
                header, data = _from_rows(ws.iter_rows(values_only=True), max_rows)
            except ExcelError as exc:
                last = exc
                if "بیش از" in str(exc):
                    raise
                continue
            if data:
                return header, data, ws.title
        raise last or ExcelError("هیچ برگه‌ای دارای ردیف داده نبود.")
    finally:
        wb.close()


def _read_csv(raw: bytes, max_rows):
    if raw[:2] == b"PK":  # فایل zip/xlsx که پسوندش را csv کرده‌اند
        raise ExcelError("این فایل در واقع اکسل (xlsx) است ولی پسوندش csv است؛ پسوند را به xlsx تغییر دهید.")
    for enc in ("utf-8-sig", "cp1256", "utf-16"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ExcelError("کدگذاری فایل CSV شناخته نشد؛ آن را با UTF-8 ذخیره کنید.")
    sample = text[:4096]
    delim = max(",;\t", key=sample.count) if any(d in sample for d in ",;\t") else ","
    try:
        header, data = _from_rows(csv.reader(io.StringIO(text), delimiter=delim), max_rows)
    except csv.Error:
        raise ExcelError("فایل CSV خراب است یا سلولی بسیار بزرگ دارد؛ فایل را با اکسل باز و دوباره ذخیره کنید.") from None
    return header, data, ""


def parse_upload(uploaded, max_rows=2000):
    """
    فایل آپلودشده را می‌خواند. خروجی: (columns, rows, sheet_name).
    columns: فهرست نام ستون‌ها | rows: فهرست فهرست‌های متنی هم‌طول columns.
    """
    name = (getattr(uploaded, "name", "") or "").lower()
    if uploaded.size > MAX_FILE_BYTES:
        raise ExcelError("حجم فایل نباید بیشتر از ۵ مگابایت باشد.")
    raw = uploaded.read()
    if name.endswith(".xlsx") or name.endswith(".xlsm"):
        header, data, sheet = _read_xlsx(raw, max_rows)
    elif name.endswith(".csv"):
        header, data, sheet = _read_csv(raw, max_rows)
    elif name.endswith(".xls"):
        raise ExcelError("فرمت قدیمی xls پشتیبانی نمی‌شود؛ فایل را در اکسل با «Save As» به‌صورت xlsx ذخیره کنید.")
    else:
        raise ExcelError("فقط فایل xlsx یا csv پذیرفته می‌شود.")
    if not data:
        raise ExcelError("در فایل هیچ ردیف دادهٔ زیر سطر عنوان‌ها پیدا نشد.")
    return header, data, sheet


# ───────────────────────── تطبیق متغیر ↔ ستون ─────────────────────────
def suggest_mapping(variables, columns):
    """
    برای هر متغیر قالب بهترین ستون را پیشنهاد می‌دهد: {متغیر: (ستون|None, 'exact'|'guess'|'')}.
    exact = نام یکسان (با نرمال‌سازی)؛ guess = شباهت زیاد (کاربر باید تأیید کند).
    """
    import difflib

    by_norm = {norm_name(c): c for c in columns}
    used, result = set(), {}
    for v in variables:  # اول تطبیق دقیق
        c = by_norm.get(norm_name(v))
        if c is not None:
            result[v] = (c, "exact")
            used.add(c)
    for v in variables:
        if v in result:
            continue
        pool = {norm_name(c): c for c in columns if c not in used}
        close = difflib.get_close_matches(norm_name(v), list(pool), n=1, cutoff=0.78)
        if close:
            result[v] = (pool[close[0]], "guess")
            used.add(pool[close[0]])
        else:
            result[v] = (None, "")
    return result


def guess_name_pattern(columns) -> str:
    """الگوی پیش‌فرض «نام کامل» برای فهرست/جستجو، مثلاً «{نام} {نام خانوادگی}»."""
    norm = {norm_name(c): c for c in columns}
    for key in ("نام و نام خانوادگی", "نام و نام خانوادگی", "نام کامل", "full name", "name"):
        if key in norm:
            return "{%s}" % norm[key]
    first = next((norm[k] for k in ("نام", "first name", "firstname") if k in norm), None)
    last = next((norm[k] for k in ("نام خانوادگی", "فامیل", "فامیلی", "last name", "lastname", "family") if k in norm), None)
    if first and last:
        return "{%s} {%s}" % (first, last)
    return "{%s}" % columns[0] if columns else ""


def guess_lookup_column(columns):
    """ستون پیش‌فرض «کد» برای دریافت گواهی توسط خود فرد (کد ملی/کد پرسنلی)."""
    for c in columns:
        n = norm_name(c)
        if "کد ملی" in n or "کدملی" in n or "national" in n:
            return c
    for c in columns:
        n = norm_name(c)
        if "کد پرسنلی" in n or "پرسنلی" in n or "personnel" in n:
            return c
    return ""


# ───────────────────────── کد ملی ─────────────────────────
def valid_national_code(s) -> bool:
    s = to_ascii_digits(s)
    if not re.fullmatch(r"\d{10}", s) or len(set(s)) == 1:
        return False
    total = sum(int(s[i]) * (10 - i) for i in range(9))
    r = total % 11
    return int(s[9]) == (r if r < 2 else 11 - r)


def is_national_code_header(name) -> bool:
    n = norm_name(name)
    return "کد ملی" in n or "کدملی" in n or "national" in n


def is_personnel_header(name) -> bool:
    n = norm_name(name)
    return any(k in n for k in ("پرسنلی", "کارمندی", "personnel", "employee", "staff id"))


def detect_identifier_columns(columns):
    """→ (ستون کد ملی | '', ستون شمارهٔ پرسنلی | '') بر اساس عنوان ستون‌ها."""
    nat = next((c for c in columns if is_national_code_header(c)), "")
    per = next((c for c in columns if c != nat and is_personnel_header(c)), "")
    return nat, per


def fix_national_code(value) -> str:
    """صفر ابتدایی که اکسل از کد ملی ۸ یا ۹ رقمی انداخته برمی‌گردد."""
    d = to_ascii_digits(value)
    if re.fullmatch(r"\d{8,9}", d):
        return d.zfill(10)
    return value


def lookup_key(value) -> str:
    """کلید یکتا و نرمال‌شده برای جست‌وجوی «گواهی من»: ارقام ASCII و بدون فاصله/خط‌تیره، حروف کوچک."""
    return re.sub(r"[\s\-_/.]", "", to_ascii_digits(norm_name(value)))[:64]
