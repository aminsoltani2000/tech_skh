"""تبدیل نشانی ویدئو (آپارات، یوتیوب، ویمئو) به نشانی «قابل‌جاسازی» (iframe).

فقط الگوهای شناخته‌شده پذیرفته می‌شوند؛ شناسهٔ ویدئو با regex سخت‌گیرانه استخراج و نشانی نهایی از روی
قالب ثابت ساخته می‌شود، پس نشانی ورودی هرگز مستقیم داخل iframe نمی‌رود.
"""
import re
from urllib.parse import parse_qs, urlparse

_ID = re.compile(r"^[A-Za-z0-9_-]{3,40}$")
_NUM = re.compile(r"^\d{4,20}$")


def _host_is(host, domain):
    return host == domain or host.endswith("." + domain)


def video_embed_url(url):
    """نشانی iframe یا None اگر ویدئو شناخته نشد."""
    try:
        u = urlparse((url or "").strip())
    except ValueError:
        return None
    if u.scheme not in ("http", "https"):
        return None
    host = (u.hostname or "").lower()
    parts = [p for p in u.path.split("/") if p]

    if _host_is(host, "aparat.com"):
        # https://www.aparat.com/v/AbCdE  |  .../video/video/embed/videohash/AbCdE/vt/frame
        vid = None
        if len(parts) >= 2 and parts[0] == "v":
            vid = parts[1]
        elif "videohash" in parts:
            i = parts.index("videohash")
            vid = parts[i + 1] if i + 1 < len(parts) else None
        if vid and _ID.match(vid):
            return f"https://www.aparat.com/video/video/embed/videohash/{vid}/vt/frame"
        return None

    if host == "youtu.be" or _host_is(host, "youtube.com"):
        vid = None
        if host == "youtu.be":
            vid = parts[0] if parts else None
        elif parts[:1] == ["watch"]:
            vid = (parse_qs(u.query).get("v") or [None])[0]
        elif len(parts) >= 2 and parts[0] in ("embed", "shorts", "live", "v"):
            vid = parts[1]
        if vid and re.match(r"^[A-Za-z0-9_-]{11}$", vid):
            return f"https://www.youtube-nocookie.com/embed/{vid}"
        return None

    if _host_is(host, "vimeo.com"):
        vid = next((p for p in reversed(parts) if _NUM.match(p)), None)
        if vid:
            return f"https://player.vimeo.com/video/{vid}"
        return None

    return None
