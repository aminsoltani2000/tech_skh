import re

import nh3
from django.conf import settings

# تصویری که نشانی‌اش (مثلاً data:) حذف شده، فقط یک تگ خالی و بی‌فایده می‌ماند
_IMG_WITHOUT_SRC = re.compile(r"<img(?![^>]*\bsrc=)[^>]*>", re.IGNORECASE)


def sanitize_html(html: str) -> str:
    """HTML ورودی را بر اساس فهرست سفید settings.RICH_TEXT پاک‌سازی می‌کند (ضد XSS)."""
    cfg = settings.RICH_TEXT
    out = nh3.clean(
        html,
        tags=set(cfg["tags"]),
        attributes={tag: set(attrs) for tag, attrs in cfg["attributes"].items()},
        url_schemes=set(cfg["url_schemes"]),
        link_rel="noopener noreferrer nofollow",
    )
    return _IMG_WITHOUT_SRC.sub("", out)
