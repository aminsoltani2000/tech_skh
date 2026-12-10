"""
فهرست فونت‌های گواهی.

هر فایل .ttf/.otf داخل  static/fonts/certs/  خودکار شناسایی می‌شود. برای افزودن فونت تازه فقط فایلش را
همان‌جا بگذارید (و سرویس را راه‌اندازی مجدد کنید):

    Vazirmatn-Regular.ttf + Vazirmatn-Bold.ttf   →  خانوادهٔ «Vazirmatn» با دو وزن
    Sahel.ttf + Sahel-Bold.ttf                   →  خانوادهٔ «Sahel»
    MyFont.ttf                                    →  خانوادهٔ «MyFont» (فقط معمولی؛ ضخیم مصنوعی ساخته می‌شود)

فایل‌هایی با سبک‌های دیگر (Italic، Light، Medium و...) نادیده گرفته می‌شوند.

شرط مهم: فونت باید «شکل‌های ارائه‌ای عربی» (Arabic Presentation Forms-B) را داشته باشد، چون رندر سمت
سرور حروف را با arabic-reshaper وصل می‌کند. فونت‌هایی که فقط با OpenType شکل می‌گیرند (مثل Aref Ruqaa
یا Lalezar) روی گواهی به‌صورت مربع دیده می‌شوند. همهٔ فونت‌های همراه این بسته آزموده شده‌اند.
"""
import os

from django.conf import settings
from django.templatetags.static import static

FONT_SUBDIR = os.path.join("fonts", "certs")
DEFAULT_FAMILY = "Vazirmatn"

LABELS = {
    "Vazirmatn": "وزیرمتن (مدرن)",
    "Sahel": "ساحل",
    "Shabnam": "شبنم",
    "Samim": "صمیم",
    "Amiri": "امیری (نسخ کلاسیک، رسمی)",
}


def _roots():
    roots = []
    for d in getattr(settings, "STATICFILES_DIRS", []) or []:
        roots.append(str(d[1] if isinstance(d, (tuple, list)) else d))
    base = getattr(settings, "BASE_DIR", None)
    if base:
        roots.append(os.path.join(str(base), "static"))
    sr = getattr(settings, "STATIC_ROOT", None)
    if sr:
        roots.append(str(sr))
    seen, out = set(), []
    for r in roots:
        r = os.path.abspath(r)
        if r not in seen:
            seen.add(r)
            out.append(r)
    return out


_scan_cache = {"sig": None, "value": {}}


def _signature():
    sig = []
    for root in _roots():
        d = os.path.join(root, FONT_SUBDIR)
        try:
            sig.append((d, os.stat(d).st_mtime_ns))
        except OSError:
            sig.append((d, None))
    return tuple(sig)


def scan_fonts() -> dict:
    """{family: {'regular': مسیر|None, 'bold': مسیر|None, 'regular_file':..., 'bold_file':...}} (کش‌شده)."""
    sig = _signature()
    if _scan_cache["sig"] == sig:
        return _scan_cache["value"]
    value = _scan_uncached()
    _scan_cache["sig"], _scan_cache["value"] = sig, value
    return value


def _scan_uncached() -> dict:
    fams = {}
    for root in _roots():
        d = os.path.join(root, FONT_SUBDIR)
        if not os.path.isdir(d):
            continue
        for fn in sorted(os.listdir(d)):
            stem, ext = os.path.splitext(fn)
            if ext.lower() not in (".ttf", ".otf"):
                continue
            if "-" in stem:
                fam, style = stem.rsplit("-", 1)
                style = style.lower()
            else:
                fam, style = stem, "regular"
            if style not in ("regular", "bold"):
                continue
            slot = fams.setdefault(fam, {"regular": None, "bold": None, "regular_file": None, "bold_file": None})
            if slot[style] is None:  # اولین ریشه برنده است
                slot[style] = os.path.join(d, fn)
                slot[style + "_file"] = fn
    return {k: v for k, v in fams.items() if v["regular"] or v["bold"]}


def list_fonts() -> list:
    """فهرست برای طراح (با آدرس استاتیک برای @font-face)."""
    out = []
    for fam, v in sorted(scan_fonts().items(), key=lambda kv: (kv[0] != DEFAULT_FAMILY, kv[0])):
        out.append({
            "family": fam,
            "label": LABELS.get(fam, fam),
            "regular": static(f"fonts/certs/{v['regular_file']}") if v["regular_file"] else None,
            "bold": static(f"fonts/certs/{v['bold_file']}") if v["bold_file"] else None,
        })
    return out


def family_names() -> list:
    return list(scan_fonts().keys())


def default_family() -> str:
    fams = family_names()
    if DEFAULT_FAMILY in fams:
        return DEFAULT_FAMILY
    return fams[0] if fams else DEFAULT_FAMILY


def make_resolver():
    """resolve(family, bold) → (مسیر فایل یا None، آیا ضخامت باید مصنوعی ساخته شود)."""
    fams = scan_fonts()
    fallback = fams.get(DEFAULT_FAMILY) or (next(iter(fams.values())) if fams else None)

    def resolve(family, bold):
        v = fams.get(family) or fallback
        if not v:
            return None, False
        if bold:
            if v["bold"]:
                return v["bold"], False
            return (v["regular"] or None), True
        return (v["regular"] or v["bold"]), False

    return resolve
