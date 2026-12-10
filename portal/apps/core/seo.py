"""
ابزارهای سئو (فقط توابع خالص؛ بدون Query).

* کلمات کلیدی: برچسب‌های Prefetch‌شدهٔ شیء + کلمات پیش‌فرض سایت (`site_config.seo.default_keywords`).
  اگر برچسب‌ها Prefetch نشده باشند، عمداً نادیده گرفته می‌شوند تا Query اضافه ایجاد نشود.
* داده‌ساختاریافته (JSON-LD): Organization + WebSite برای صفحهٔ اصلی، Article/NewsArticle برای صفحهٔ محتوا.
"""
from django.conf import settings

MAX_KEYWORDS = 12


def keywords_for(obj=None):
    """فهرست یکتای کلمات کلیدی: برچسب‌های شیء (اگر از قبل بارگذاری شده) + پیش‌فرض‌های سایت."""
    names = []
    if obj is not None:
        tags = getattr(obj, "_prefetched_objects_cache", {}).get("tags")
        if tags is not None:
            names = [t.name for t in tags]
    names += list(settings.SITE_CONFIG["seo"].get("default_keywords", ()))
    seen, out = set(), []
    for n in names:
        n = (n or "").strip()
        if n and n not in seen:
            seen.add(n)
            out.append(n)
    return out[:MAX_KEYWORDS]


def site_jsonld(request):
    """سازمان + وب‌سایت برای صفحهٔ اصلی. نشانی از خود درخواست گرفته می‌شود (نه از site_url نمونهٔ تنظیمات)."""
    ident = settings.SITE_CONFIG["identity"]
    root = request.build_absolute_uri("/")
    same_as = [s["url"] for s in settings.SITE_CONFIG.get("social", ()) if s.get("url")]
    org = {"@type": "Organization", "@id": root + "#organization", "name": ident["organization_name"]
           if ident.get("organization_name") else ident["name"], "url": root}
    if same_as:
        org["sameAs"] = same_as
    site = {"@type": "WebSite", "@id": root + "#website", "name": ident["name"], "url": root,
            "inLanguage": ident["language_code"], "publisher": {"@id": org["@id"]}}
    return {"@context": "https://schema.org", "@graph": [org, site]}


def article_jsonld(obj, *, url, image="", description=""):
    """Article (برای خبر: NewsArticle). اگر شیء عنوان یا تاریخ انتشار نداشته باشد None برمی‌گرداند."""
    title = getattr(obj, "title", "")
    published = getattr(obj, "published_at", None)
    if not title or not published:
        return None
    ident = settings.SITE_CONFIG["identity"]
    data = {
        "@context": "https://schema.org",
        "@type": "NewsArticle" if type(obj).__name__ == "News" else "Article",
        "headline": str(title)[:110],
        "datePublished": published.isoformat(),
        "dateModified": (getattr(obj, "updated_at", None) or published).isoformat(),
        "mainEntityOfPage": url,
        "inLanguage": ident["language_code"],
        "publisher": {"@type": "Organization", "name": ident.get("organization_name") or ident["name"]},
    }
    if description:
        data["description"] = description
    if image:
        data["image"] = [image]
    author = getattr(obj, "author", None) if getattr(obj, "author_id", None) else None
    if author is not None:
        data["author"] = {"@type": "Person", "name": str(author)}
    return data
