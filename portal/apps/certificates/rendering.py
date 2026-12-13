"""
موتور رندر گواهی (Pillow + arabic-reshaper + python-bidi؛ بدون وابستگی به Django).

نکتهٔ فارسی: Pillow به‌تنهایی حروف را وصل نمی‌کند و جهت متن را برعکس می‌کشد. پس هر «کلمه» اول با
arabic-reshaper وصل و با python-bidi به ترتیب بصری می‌رود و با موتور BASIC (نه Raqm) کشیده می‌شود.
شکستن خط‌ها بر اساس کلمه و پیش از شکل‌دهی انجام می‌شود. چون هر کلمه جدا کشیده می‌شود، هر کلمه می‌تواند
فونت/اندازه/رنگ/بولد/زیرخط خودش را داشته باشد (متن غنی ساده)، و عبارت‌های لاتین پشت‌سرهم (مثل KH-1405)
با ترتیب چپ‌به‌راستِ درست کنار متن فارسی می‌نشینند.
"""
import math
import re
import unicodedata

import arabic_reshaper
from PIL import Image, ImageDraw, ImageFont, ImageOps

from .design import VAR_RE, norm_name, paras_from_text
from .qr import draw_qr

try:  # python-bidi >= 0.5
    from bidi import get_display
except ImportError:  # نسخه‌های قدیمی‌تر
    from bidi.algorithm import get_display

_TO_FA = str.maketrans("0123456789٠١٢٣٤٥٦٧٨٩", "۰۱۲۳۴۵۶۷۸۹۰۱۲۳۴۵۶۷۸۹")
_font_cache = {}
MAX_VALUE_LEN = 300          # بیشینهٔ نویسهٔ مقدار هر متغیر (سلول چندده‌هزار نویسه‌ای رندر را کند می‌کرد)
_BAD = dict.fromkeys(map(ord, "\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069\ufeff"), None)
_ARABIC_CH = re.compile(r"[\u0600-\u06FF\u0750-\u077F\uFB50-\uFDFF\uFE70-\uFEFF]")
_LATIN_CH = re.compile(r"[A-Za-z]")
_VAR_OR_TEXT = re.compile(r"(\{[^{}\n]{1,60}\})")


def to_persian_digits(text) -> str:
    return "" if text is None else str(text).translate(_TO_FA)


def clean_value(v, limit=MAX_VALUE_LEN) -> str:
    """مقدار یک سلول برای چاپ: یک‌خطی، بدون نویسهٔ کنترلی/جهت‌دهندهٔ پنهان، با سقف طول."""
    s = "" if v is None else str(v)
    s = s.translate(_BAD)
    s = "".join(" " if unicodedata.category(ch) == "Cc" else ch for ch in s)
    return re.sub(r"[ \t]+", " ", s).strip()[:limit]


def shape(text: str) -> str:
    """وصل‌کردن حروف فارسی + مرتب‌سازی راست‌به‌چپ برای کشیدن با Pillow."""
    return get_display(arabic_reshaper.reshape(text))


def _load_font(path, size):
    key = (path, size)
    if key not in _font_cache:
        if len(_font_cache) > 600:
            _font_cache.clear()
        if path:
            _font_cache[key] = ImageFont.truetype(path, size, layout_engine=ImageFont.Layout.BASIC)
        else:
            _font_cache[key] = ImageFont.load_default(size)
    return _font_cache[key]


def compose_text(template: str, values: dict, digits: bool = True) -> str:
    """جایگزینی {متغیر}ها در یک متن ساده (برای نام صاحب گواهی و ...). متغیر ناشناخته خالی می‌شود."""
    lookup = {norm_name(k): v for k, v in values.items()}
    text = VAR_RE.sub(lambda m: clean_value(lookup.get(norm_name(m.group(1)), "")), template or "")
    text = "\n".join(re.sub(r"[ \t]+", " ", ln).strip() for ln in text.split("\n")).strip("\n")
    return to_persian_digits(text) if digits else text


# ───────────────────────── متن غنی: توکن‌ها و خط‌ها ─────────────────────────
def _is_ltr(word: str) -> bool:
    return bool(_LATIN_CH.search(word)) and not _ARABIC_CH.search(word)


def _has_rtl_letter(word: str) -> bool:
    """حرف فارسی/عربی دارد؟ (ارقام فارسی حساب نمی‌شوند؛ آن‌ها در بند LTR مثل عدد لاتین رفتار می‌کنند)"""
    return any(c.isalpha() and _ARABIC_CH.match(c) for c in word)


def _substitute(text: str, lookup: dict) -> str:
    return VAR_RE.sub(lambda m: clean_value(lookup.get(norm_name(m.group(1)), "")), text)


def _build_groups(paragraph, el, lookup):
    """
    یک بند ← فهرست «گروه کلمه». هر گروه = کلماتی که بین‌شان فاصله نیست (مثلاً دو تکهٔ هم‌چسبِ بولد/معمولی).
    هر توکن: {text, family, bold, scale, color, u}.
    """
    digits = el.get("digits", True)
    groups, cur, glued = [], [], False
    for run in paragraph.get("r", []):
        text = _substitute(run.get("t", ""), lookup)
        if digits:
            text = to_persian_digits(text)
        style = {
            "family": run.get("f") or el.get("font"), "bold": bool(run.get("b") or el.get("bold")),
            "scale": float(run.get("s", 1.0)), "color": run.get("c") or el.get("color", "#000000"),
            "u": bool(run.get("u")), "i": bool(run.get("i")), "k": bool(run.get("k")),
        }
        for m in re.finditer(r"(\s+)|(\S+)", text):
            if m.group(1):
                if cur:
                    groups.append(cur)
                    cur = []
                glued = False
                continue
            word = m.group(2)
            tok = dict(style, text=word, shaped=shape(word), ltr=_is_ltr(word), rtl=_has_rtl_letter(word))
            if glued and cur:
                cur.append(tok)
            else:
                if cur:
                    groups.append(cur)
                cur = [tok]
            glued = True
        # پایان run: اگر با فاصله تمام نشده، اولین کلمهٔ run بعدی به این گروه می‌چسبد (glued می‌ماند)
    if cur:
        groups.append(cur)
    return groups


class _Sizer:
    """اندازه‌گیری توکن‌ها در یک اندازهٔ پایه (با کش فونت)."""

    def __init__(self, draw, resolve_font, base):
        self.draw, self.resolve, self.base = draw, resolve_font, base

    def font_for(self, tok):
        path, fake = self.resolve(tok["family"], tok["bold"])
        size = max(8, int(round(self.base * tok["scale"])))
        return _load_font(path, size), size, (max(1, size // 28) if fake else 0)

    def measure(self, groups):
        """برای هر توکن width/font/size/stroke می‌گذارد و عرض هر گروه را برمی‌گرداند."""
        widths = []
        for g in groups:
            w = 0.0
            for tok in g:
                font, size, stroke = self.font_for(tok)
                tok["font"], tok["size"], tok["stroke"] = font, size, stroke
                tok["w"] = self.draw.textlength(tok["shaped"], font=font) + 2 * stroke
                w += tok["w"]
            widths.append(w)
        return widths


def _space_width(draw, resolve_font, el, base):
    path, _ = resolve_font(el.get("font"), el.get("bold"))
    font = _load_font(path, max(8, int(round(base))))
    return max(2.0, draw.textlength(shape("ا ا"), font=font) - draw.textlength(shape("اا"), font=font))


def _break_lines(group_widths, groups, space, box_w):
    """شکستن حریصانه: فهرست خط‌ها؛ هر خط = [اندیس گروه‌ها]."""
    lines, cur, cur_w = [], [], 0.0
    for i, w in enumerate(group_widths):
        add = w if not cur else space + w
        if cur and cur_w + add > box_w:
            lines.append(cur)
            cur, cur_w = [i], w
        else:
            cur.append(i)
            cur_w += add
    if cur:
        lines.append(cur)
    return lines


def _visual_order(idxs, groups):
    """ترتیب بصری از راست به چپ: گروه‌های لاتینِ متوالی داخلشان چپ‌به‌راست خوانده می‌شوند."""
    out, i = [], 0
    while i < len(idxs):
        if all(t["ltr"] for t in groups[idxs[i]]):
            j = i
            while j < len(idxs) and all(t["ltr"] for t in groups[idxs[j]]):
                j += 1
            out.extend(reversed(idxs[i:j]))
            i = j
        else:
            out.append(idxs[i])
            i += 1
    return out


def _visual_order_ltr(idxs, groups):
    """
    ترتیب بصری چپ‌به‌راست (بند LTR): گروه‌ها به ترتیب نوشتن می‌آیند، ولی دنبالهٔ کلمه‌های غیرلاتین که
    دست‌کم یک کلمهٔ فارسی/عربی دارند (به‌همراه عددهای کنارشان) داخل خودشان راست‌به‌چپ خوانده می‌شوند.
    عددها و علامت‌های میان متن لاتین (مثل شماره تلفن) به همان ترتیب نوشتن می‌مانند.
    """
    out, i = [], 0
    while i < len(idxs):
        if all(t["ltr"] for t in groups[idxs[i]]):
            out.append(idxs[i])
            i += 1
            continue
        j = i
        while j < len(idxs) and not all(t["ltr"] for t in groups[idxs[j]]):
            j += 1
        run = idxs[i:j]
        has_rtl = any(t["rtl"] for g in run for t in groups[g])
        out.extend(reversed(run) if has_rtl else run)
        i = j
    return out


ITALIC_SHEAR = 0.2      # فونت‌های فارسی ایتالیک ندارند؛ کجی ساختگی (حدود ۱۱ درجه)


def _draw_token(img, draw, t, gx, baseline):
    """یک کلمه را با لبهٔ راست در gx می‌کشد؛ اگر ایتالیک باشد روی ماسک جدا کشیده و کج می‌شود."""
    if not t.get("i") or img is None:
        draw.text((gx, baseline), t["shaped"], font=t["font"], fill=t["color"], anchor="rs",
                  stroke_width=t["stroke"], stroke_fill=t["color"])
        return
    font, size = t["font"], t["size"]
    asc, desc = font.getmetrics()
    pad = int(size * 0.5) + 2
    mw, mh = int(math.ceil(t["w"])) + 2 * pad, asc + desc + 2 * pad
    mb = pad + asc                                  # خط پایهٔ متن داخل ماسک
    mask = Image.new("L", (mw, mh), 0)
    ImageDraw.Draw(mask).text((mw - pad, mb), t["shaped"], font=font, fill=255, anchor="rs",
                              stroke_width=t["stroke"], stroke_fill=255)
    mask = mask.transform(mask.size, Image.AFFINE, (1, ITALIC_SHEAR, -ITALIC_SHEAR * mb, 0, 1, 0),
                          resample=Image.BICUBIC)
    img.paste(t["color"], (int(round(gx)) - (mw - pad), int(round(baseline)) - mb), mask)


def _draw_text_element(draw, W, H, el, resolve_font, values, img=None):
    """عنصر متنی (متن غنی با متغیر). values: {نام متغیر: مقدار}."""
    paras = el.get("paras")
    if not paras:
        paras = paras_from_text(el.get("text", ""))
    lookup = {norm_name(k): v for k, v in values.items()}
    box_w, box_h = max(1.0, el["w"] * W), max(1.0, el["h"] * H)
    cx, cy = el["x"] * W, el["y"] * H
    base0 = max(8.0, el["size"] * H)
    min_base = max(8.0, base0 * 0.4)
    lh = float(el.get("line_height", 1.7))
    multiline = bool(el.get("multiline")) or len(paras) > 1
    default_align = el.get("align", "center")

    para_groups = [_build_groups(p, el, lookup) for p in paras]
    if not any(para_groups):
        return
    if not multiline:   # یک خط: همهٔ بندها پشت هم
        para_groups = [[g for pg in para_groups for g in pg]]
    aligns = [(p.get("a") or default_align) for p in paras] if multiline else [default_align]
    dirs = [(p.get("d") or "rtl") for p in paras] if multiline else [(paras[0].get("d") or "rtl")]

    base = base0
    while True:
        sizer = _Sizer(draw, resolve_font, base)
        space = _space_width(draw, resolve_font, el, base)
        laid, widest, need_h = [], 0.0, 0.0
        for groups in para_groups:
            gw = sizer.measure(groups)
            if multiline:
                lines = _break_lines(gw, groups, space, box_w) or [[]]
            else:
                lines = [list(range(len(groups)))]
            for ln in lines:
                lw = sum(gw[i] for i in ln) + space * max(0, len(ln) - 1)
                widest = max(widest, lw)
                top_size = max((t["size"] for i in ln for t in groups[i]), default=int(base))
                need_h += top_size * (lh if multiline else 1.0)
            laid.append((groups, gw, lines))
        if (widest <= box_w and (not multiline or need_h <= box_h)) or base <= min_base:
            break
        base = max(min_base, base - max(1.0, base / 25))

    # چینش عمودی
    line_infos = []
    for pi, (groups, gw, lines) in enumerate(laid):
        for li, ln in enumerate(lines):
            toks = [t for i in ln for t in groups[i]]
            top_size = max((t["size"] for t in toks), default=int(base))
            big = max(toks, key=lambda t: t["size"]) if toks else None
            asc, desc = (big["font"].getmetrics() if big else (top_size, 0))
            line_h = top_size * (lh if multiline else 1.0)
            line_infos.append({"groups": groups, "gw": gw, "ln": ln, "pi": pi, "last": li == len(lines) - 1,
                               "h": line_h, "asc": asc, "desc": desc})
    block_h = sum(i["h"] for i in line_infos)
    y = cy - block_h / 2

    for info in line_infos:
        groups, gw, ln = info["groups"], info["gw"], info["ln"]
        baseline = y + (info["h"] - (info["asc"] + info["desc"])) / 2 + info["asc"]
        y += info["h"]
        if not ln:
            continue
        ltr_para = dirs[info["pi"] if multiline else 0] == "ltr"
        order = _visual_order_ltr(ln, groups) if ltr_para else _visual_order(ln, groups)
        align = aligns[info["pi"]] if multiline else aligns[0]
        start_side = "left" if ltr_para else "right"        # سمت شروع خط در این جهت
        total = sum(gw[i] for i in order) + space * (len(order) - 1)
        gap = space
        if align == "justify" and not info["last"] and len(order) > 1:
            g = (box_w - sum(gw[i] for i in order)) / (len(order) - 1)
            if 0 <= g <= max(space * 4, base * 0.9):
                gap, total = g, box_w
            else:
                align = start_side
        a = start_side if align == "justify" else align
        if ltr_para:                                        # x = لبهٔ چپ خط؛ پیش می‌رود به راست
            if a == "left":
                x = cx - box_w / 2
            elif a == "right":
                x = cx + box_w / 2 - total
            else:
                x = cx - total / 2
        else:                                               # x = لبهٔ راست خط؛ پیش می‌رود به چپ
            if a == "right":
                x = cx + box_w / 2
            elif a == "left":
                x = cx - box_w / 2 + total
            else:
                x = cx + total / 2
        for gi in order:
            toks = list(groups[gi])
            if ltr_para:
                if not any(t["rtl"] for t in toks):
                    toks.reverse()          # اجزای هم‌چسبِ غیرفارسی چپ‌به‌راست
            elif all(t["ltr"] for t in toks):
                toks.reverse()              # اجزای هم‌چسبِ لاتین چپ‌به‌راست
            gx = x + gw[gi] if ltr_para else x      # لبهٔ راستِ گروه
            for t in toks:
                _draw_token(img, draw, t, gx, baseline)
                thick = max(1, t["size"] // 16)
                if t["u"]:
                    uy = baseline + t["size"] * 0.16
                    draw.rectangle([gx - t["w"], uy, gx, uy + thick - 1], fill=t["color"])
                if t["k"]:
                    ky = baseline - t["size"] * 0.3
                    draw.rectangle([gx - t["w"], ky, gx, ky + thick - 1], fill=t["color"])
                gx -= t["w"]
            x += gw[gi] + gap if ltr_para else -(gw[gi] + gap)


# ───────────────────────── تصویر امضا/مهر ─────────────────────────
def _paste_contain(img, pic, cx, cy, box_w, box_h):
    pic = pic.convert("RGBA")
    scale = min(box_w / pic.width, box_h / pic.height)
    w, h = max(1, int(pic.width * scale)), max(1, int(pic.height * scale))
    pic = pic.resize((w, h), Image.LANCZOS)
    img.paste(pic, (int(round(cx - w / 2)), int(round(cy - h / 2))), pic)


def _plain_el(base, text, y_rel, h_rel, size, bold):
    return {"x": base["x"], "y": y_rel, "w": base["w"], "h": h_rel, "size": size, "font": base.get("font"),
            "bold": bold, "color": base.get("color", "#000000"), "align": "center", "multiline": False,
            "paras": paras_from_text(text), "digits": True}


def _draw_signature(img, draw, W, H, el, signer, resolve_font):
    if signer is None or signer.get("signature") is None:
        return
    box_w, box_h = el["w"] * W, el["h"] * H
    cx, cy = el["x"] * W, el["y"] * H
    if not el.get("caption"):
        _paste_contain(img, signer["signature"], cx, cy, box_w, box_h)
        return
    img_h = box_h * 0.6     # امضا بالا (۶۰٪)، نام و سمت پایین
    _paste_contain(img, signer["signature"], cx, cy - box_h / 2 + img_h / 2, box_w, img_h)
    size = el.get("size", 0.022)
    top = cy - box_h / 2 + img_h
    name = clean_value(signer.get("name"))
    if name:
        _draw_text_element(draw, W, H, _plain_el(el, name, (top + box_h * 0.2) / H, box_h * 0.2 / H, size, True),
                           resolve_font, {})
    title = clean_value(signer.get("title"))
    if title:
        _draw_text_element(draw, W, H, _plain_el(el, title, (top + box_h * 0.42) / H, box_h * 0.2 / H, size * 0.9, False),
                           resolve_font, {})


# ───────────────────────── ورودی اصلی ─────────────────────────
def render_certificate(background: Image.Image, elements, values: dict, resolve_font, signers=None,
                       verify_url: str = "", max_width=None, stamps=None) -> Image.Image:
    """
    پس‌زمینه + عناصر → تصویر نهایی (RGB).
      values  : {نام متغیر: مقدار}
      signers : {شناسه: {'signature': PIL|None, 'name': str, 'title': str}}
      stamps  : {شناسهٔ مهر: PIL|None}  (مهر و نشان‌ها از امضاکننده‌ها جدا هستند)
      verify_url : نشانی داخل QR (اگر خالی باشد QR کشیده نمی‌شود)
      max_width فقط برای پیش‌نمایش سریع است.
    """
    signers = signers or {}
    stamps = stamps or {}
    img = ImageOps.exif_transpose(background).convert("RGB")
    if max_width and img.width > max_width:
        ratio = max_width / img.width
        img = img.resize((max_width, max(1, int(img.height * ratio))), Image.LANCZOS)
    W, H = img.size
    draw = ImageDraw.Draw(img)

    for el in elements:
        t = el["type"]
        if t == "text":
            _draw_text_element(draw, W, H, el, resolve_font, values, img)
        elif t == "signature":
            _draw_signature(img, draw, W, H, el, signers.get(el.get("signer")), resolve_font)
        elif t == "stamp":
            pic = stamps.get(el.get("stamp"))
            if pic is not None:
                _paste_contain(img, pic, el["x"] * W, el["y"] * H, el["w"] * W, el["h"] * H)
        elif t == "qr" and verify_url:
            side = int(min(el["w"] * W, el["h"] * H))
            if side >= 21:
                draw_qr(img, verify_url, el["x"] * W, el["y"] * H, side, el.get("color", "#000000"),
                        plain=bool(el.get("plain")))
    return img
