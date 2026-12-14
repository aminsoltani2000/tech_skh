"""
طرح قالب گواهی: قرارداد عناصر، متغیرها و اعتبارسنجی طرحی که از طراح (مرورگر) می‌آید.
این فایل به Django وابسته نیست تا راحت تست شود.

یک قالب = تصویر پس‌زمینه + فهرستی از «عنصر»ها. هر عنصر یکی از این نوع‌هاست:

    text       متن؛ می‌تواند متغیر داشته باشد: «از جناب‌آقای {نام} {نام خانوادگی} تقدیر می‌شود»
    signature  تصویر امضای یکی از «امضاکننده»های ذخیره‌شده (اختیاری: زیرش نام و سمت)
    stamp      تصویر یکی از «مهر و نشان»های ذخیره‌شده (مستقل از امضاکننده؛ کلید stamp = شناسهٔ مهر)
    qr         QR کد استعلام (به صفحهٔ اعتبارسنجی سایت می‌رود)

متغیر = هر چیزِ داخل { }. اگر نامش یکی از «متغیرهای آماده» باشد از سیستم پر می‌شود
(شماره گواهی، تاریخ صدور، کد استعلام، عنوان گواهی)، وگرنه نام یکی از ستون‌های فایل اکسل است.

متن قالب «غنی» ولی ساده است (نه به پیچیدگی Word): هر عنصر متنی فهرستی از «بند» (paras) دارد؛
هر بند تراز خودش (a) و جهت خودش (d: rtl/ltr) را دارد و از «تکه»‌هایی (runs) ساخته شده که هر کدام می‌توانند
بولد (b)، ایتالیک (i)، زیرخط‌دار (u)، خط‌خورده (k)، فونت/اندازه/رنگ متفاوت داشته باشند:

    {"a": "center", "r": [{"t": "سلام ", "b": 0}, {"t": "{نام}", "b": 1, "u": 1, "f": "Amiri", "s": 1.3, "c": "#8a6a1f"}]}

مختصات همه نسبی (۰ تا ۱) است:
    x, y = مرکز کادر | w, h = عرض و ارتفاع کادر | size = اندازهٔ فونت نسبت به ارتفاع تصویر
"""
import re
import unicodedata

ELEMENT_TYPES = ("text", "signature", "stamp", "qr")
ALIGNS = ("right", "center", "left", "justify")
DIRS = ("rtl", "ltr")          # جهت بند: راست‌به‌چپ / چپ‌به‌راست (خالی = راست‌به‌چپ)
MAX_ELEMENTS = 40
MAX_TEXT = 2000
COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,16}$")
VAR_RE = re.compile(r"\{([^{}\n]{1,60})\}")

# متغیرهای آماده (نام ← توضیح). این نام‌ها از ستون‌های اکسل برتری دارند.
BUILTIN_VARIABLES = {
    "شماره گواهی": "شمارهٔ یکتای گواهی؛ خودکار (پیشوند سال شمسی + عدد ترتیبی)",
    "تاریخ صدور": "تاریخ شمسی صدور که در صفحهٔ دسته انتخاب می‌شود",
    "کد استعلام": "کد کوتاه برای استعلام صحت گواهی در سایت",
    "عنوان گواهی": "عنوان دسته (مثلاً «دورهٔ آموزشی هوش مصنوعی»)",
    "شماره نامه": "شمارهٔ نامهٔ ابلاغ/مجوز: «شماره» یا «شماره/سریال» (با افزایش خودکار سریال، یا از ستون اکسل)",
    "آموزش‌دهنده": "نام مدرس/آموزش‌دهندهٔ دوره (از تنظیمات صدور؛ اگر ثبت نشده خالی چاپ می‌شود)",
    "تاریخ اجرا": "زمان اجرای دوره (از تنظیمات صدور): یک تاریخ یا «شروع تا پایان»",
    "مقطع آموزشی": "مقطع آموزشی دوره (از تنظیمات صدور)",
    "نوع دوره": "نوع دوره: کشوری، استانی یا منطقه‌ای (از تنظیمات صدور)",
}

_ZW = dict.fromkeys(map(ord, "\u200c\u200d\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069\ufeff"), " ")
_ARABIC_FIX = str.maketrans({"ي": "ی", "ك": "ک", "ى": "ی", "ۀ": "ه", "ة": "ه"})
_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def norm_name(s) -> str:
    """نام ستون/متغیر برای مقایسه: بدون تفاوت ی/ي، ک/ك، نیم‌فاصله/فاصله و فاصله‌های اضافه."""
    s = unicodedata.normalize("NFKC", str(s or "")).translate(_ARABIC_FIX).translate(_ZW)
    return re.sub(r"\s+", " ", s).strip().lower()


def to_ascii_digits(s) -> str:
    return str(s or "").translate(_DIGITS)


def extract_variables(text: str) -> list:
    """نام متغیرهای یک متن، به ترتیب و بدون تکرار (با همان نوشتار اصلی)."""
    seen, out = set(), []
    for m in VAR_RE.finditer(text or ""):
        name = re.sub(r"\s+", " ", m.group(1)).strip()
        key = norm_name(name)
        if name and key not in seen:
            seen.add(key)
            out.append(name)
    return out


def design_variables(elements) -> list:
    """همهٔ متغیرهای به‌کاررفته در عناصر متنی یک طرح (ترتیب ظهور)."""
    seen, out = set(), []
    for el in elements or []:
        if el.get("type") != "text":
            continue
        for v in extract_variables(el.get("text", "")):
            k = norm_name(v)
            if k not in seen:
                seen.add(k)
                out.append(v)
    return out


def builtin_keys() -> dict:
    return {norm_name(k): k for k in BUILTIN_VARIABLES}


def external_variables(elements) -> list:
    """متغیرهایی که باید از ستون‌های اکسل بیایند (غیر از آماده‌ها)."""
    b = builtin_keys()
    return [v for v in design_variables(elements) if norm_name(v) not in b]


def _num(v, lo, hi, default):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return default
    if v != v:  # NaN
        return default
    return max(lo, min(hi, v))


def _txt(v, n):
    # متن چندخطی مجاز است (Enter)؛ فقط نویسه‌های کنترلی و جهت‌دهنده‌های پنهان حذف می‌شوند
    v = str(v or "").replace("\r\n", "\n").replace("\r", "\n")
    v = "".join(ch for ch in v if ch == "\n" or (ord(ch) >= 32 and unicodedata.category(ch) != "Cc"))
    v = v.translate(dict.fromkeys(map(ord, "\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"), None))
    return v[:n]


MAX_PARAS = 60
MAX_RUNS = 300
RUN_SCALE_MIN, RUN_SCALE_MAX = 0.4, 3.0


def paras_from_text(text: str, align: str = "") -> list:
    """متن ساده (هر خط یک بند) → ساختار بندها."""
    return [{"a": align, "r": [{"t": ln}] if ln else []} for ln in str(text or "").split("\n")]


def plain_text(paras) -> str:
    """متن ساده‌ی بندها؛ هر بند یک خط. برای استخراج متغیرها و نمایش."""
    return "\n".join("".join(r.get("t", "") for r in p.get("r", [])) for p in paras or [])


def clean_paras(raw, allowed_families, text_fallback=""):
    """
    پاک‌سازی بندهای ارسالی از مرورگر. خروجی: (paras, error).
    اگر raw داده نشود از text_fallback (متن ساده) ساخته می‌شود.
    """
    if raw is None:
        return paras_from_text(_txt(text_fallback, MAX_TEXT)), None
    if not isinstance(raw, list):
        return [], "ساختار متن نامعتبر است."
    if len(raw) > MAX_PARAS:
        return [], f"حداکثر {MAX_PARAS} بند در هر متن مجاز است."
    fams, out, runs_total, chars = set(allowed_families), [], 0, 0
    for p in raw:
        if not isinstance(p, dict) or not isinstance(p.get("r", []), list):
            return [], "ساختار متن نامعتبر است."
        a = p.get("a", "")
        runs = []
        for r in p.get("r", []):
            if not isinstance(r, dict):
                return [], "ساختار متن نامعتبر است."
            t = _txt(r.get("t"), MAX_TEXT).replace("\n", " ")
            if not t:
                continue
            chars += len(t)
            runs_total += 1
            if runs_total > MAX_RUNS or chars > MAX_TEXT:
                return [], "متن بیش از حد طولانی یا پراکنده است."
            f = str(r.get("f", "") or "")
            c = str(r.get("c", "") or "")
            run = {"t": t}
            if r.get("b"):
                run["b"] = 1
            if r.get("u"):
                run["u"] = 1
            if r.get("i"):
                run["i"] = 1
            if r.get("k"):
                run["k"] = 1
            if f in fams:
                run["f"] = f
            s = _num(r.get("s"), RUN_SCALE_MIN, RUN_SCALE_MAX, 1.0)
            if abs(s - 1.0) > 0.01:
                run["s"] = round(s, 2)
            if COLOR_RE.match(c):
                run["c"] = c
            # ادغام تکه‌های هم‌سبک مجاور (ویرایشگر اغلب تکه‌های ریز می‌سازد؛ مهم برای {متغیر}های شکسته)
            if runs and {k: v for k, v in runs[-1].items() if k != "t"} == {k: v for k, v in run.items() if k != "t"}:
                runs[-1]["t"] += run["t"]
            else:
                runs.append(run)
        para = {"a": a if a in ALIGNS else "", "r": runs}
        if p.get("d") in DIRS:
            para["d"] = p["d"]
        out.append(para)
    while len(out) > 1 and not out[-1]["r"]:   # بندهای خالی انتهایی
        out.pop()
    return out, None


def default_text_element(**kw):
    el = {
        "id": "", "type": "text", "x": 0.5, "y": 0.5, "w": 0.5, "h": 0.08,
        "text": "", "paras": [], "multiline": False, "font": "", "bold": False, "size": 0.04,
        "color": "#000000", "align": "center", "line_height": 1.7, "digits": True,
    }
    el.update(kw)
    return el


def clean_design(raw, allowed_families, default_family, allowed_signer_ids=None, allowed_stamp_ids=None):
    """
    اعتبارسنجی و پاک‌سازی فهرست عناصر که از مرورگر می‌آید.
    خروجی: (elements, error)؛ اگر error پر باشد elements خالی است.
    allowed_signer_ids: مجموعهٔ شناسهٔ امضاکننده‌های فعال (None = بررسی نشود).
    allowed_stamp_ids : مجموعهٔ شناسهٔ مهر و نشان‌های مجاز (None = بررسی نشود).
    """
    if not isinstance(raw, list):
        return [], "فرمت عناصر نامعتبر است."
    if len(raw) > MAX_ELEMENTS:
        return [], f"حداکثر {MAX_ELEMENTS} عنصر روی یک قالب مجاز است."

    families = set(allowed_families)
    out, used_ids = [], set()

    for i, r in enumerate(raw):
        if not isinstance(r, dict):
            return [], "فرمت یکی از عناصر نامعتبر است."
        etype = r.get("type")
        if etype not in ELEMENT_TYPES:
            return [], "نوع یکی از عناصر ناشناخته است."

        eid = str(r.get("id", "")).strip()
        if not ID_RE.match(eid) or eid in used_ids:
            eid = f"e{i + 1}"
            while eid in used_ids:
                eid += "x"
        used_ids.add(eid)

        el = {
            "id": eid, "type": etype,
            "x": _num(r.get("x"), 0, 1, 0.5), "y": _num(r.get("y"), 0, 1, 0.5),
            "w": _num(r.get("w"), 0.02, 1, 0.3), "h": _num(r.get("h"), 0.01, 1, 0.06),
        }
        if etype == "text":
            font = str(r.get("font", "")).strip()
            color = str(r.get("color", "")).strip()
            align = r.get("align")
            paras, perr = clean_paras(r.get("paras") if "paras" in r else None, families, r.get("text", ""))
            if perr:
                return [], perr
            el.update({
                "paras": paras, "text": plain_text(paras),
                "multiline": bool(r.get("multiline", False)),
                "font": font if font in families else default_family,
                "bold": bool(r.get("bold", False)),
                "size": _num(r.get("size"), 0.01, 0.30, 0.04),
                "color": color if COLOR_RE.match(color) else "#000000",
                "align": align if align in ALIGNS else "center",
                "line_height": _num(r.get("line_height"), 1.0, 3.0, 1.7),
                "digits": bool(r.get("digits", True)),
            })
        elif etype == "signature":
            try:
                sid = int(r.get("signer"))
            except (TypeError, ValueError):
                sid = None
            if sid is not None and allowed_signer_ids is not None and sid not in allowed_signer_ids:
                return [], "امضاکنندهٔ انتخاب‌شده وجود ندارد یا غیرفعال است."
            el["signer"] = sid
            el["caption"] = bool(r.get("caption", False))
            color = str(r.get("color", "")).strip()
            el["color"] = color if COLOR_RE.match(color) else "#000000"
            font = str(r.get("font", "")).strip()
            el["font"] = font if font in families else default_family
            el["size"] = _num(r.get("size"), 0.01, 0.30, 0.022)
        elif etype == "stamp":
            try:
                mid = int(r.get("stamp"))
            except (TypeError, ValueError):
                mid = None
            if mid is not None and allowed_stamp_ids is not None and mid not in allowed_stamp_ids:
                return [], "مهر یا نشان انتخاب‌شده وجود ندارد یا غیرفعال است."
            el["stamp"] = mid
        else:  # qr
            color = str(r.get("color", "")).strip()
            el["color"] = color if COLOR_RE.match(color) else "#000000"
            el["plain"] = bool(r.get("plain", False))  # بدون زمینهٔ سفید
        out.append(el)
    return out, None


def strip_excel_elements(elements) -> list:
    """برای «قالب آماده»: هر عنصر متنی که متغیر اکسل دارد کامل حذف می‌شود. شماره، تاریخ و عنوان (آماده‌ها) می‌مانند.
    امضا، مهر و نشان و QR دست‌نخورده‌اند."""
    out = []
    for el in elements or []:
        if el.get("type") == "text" and external_variables([el]):
            continue
        out.append(dict(el))
    return out


def copy_design(elements, *, text=True, sign=True, qr=True) -> list:
    """برای «کپی قالب»: فقط مواردی که کاربر تیک زده می‌ماند.
    text → متن‌های ثابت (متنی که متغیر اکسل دارد هرگز کپی نمی‌شود؛ شماره و تاریخ آماده می‌مانند)
    sign → امضا و مهر و نشان | qr → کد QR"""
    out = []
    for el in elements or []:
        t = el.get("type")
        if t == "text":
            if not text or external_variables([el]):
                continue
        elif t in ("signature", "stamp"):
            if not sign:
                continue
        elif t == "qr":
            if not qr:
                continue
        out.append(dict(el))
    return out
